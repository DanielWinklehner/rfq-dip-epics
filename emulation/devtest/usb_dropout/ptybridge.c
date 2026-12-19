/* ptybridge.c - a serial device that goes away and comes back, for the device case usb_dropout
 *
 * Built and started by ioc-pre.sh in the IOC's container (a pseudo-terminal lives in the
 * container that opened it). Standard C library only.
 *
 *   ptybridge LINK SIMHOST SIMPORT CTLPORT BAUD
 *       A pseudo-terminal behind the name LINK (a symbolic link, as /dev/mist2/<name> is one
 *       on the real computer). The bytes go both ways between its master and the device's
 *       simulator (TCP SIMHOST:SIMPORT). Towards the IOC they are paced at the line's rate
 *       (BAUD, 10 bits a byte), as a USB adapter hands them on: the simulator sends a reply
 *       or a record at once, so without the pacing nothing could cut a record in its middle.
 *       Commands on TCP CTLPORT, one line each, one line back:
 *         away      the device goes: the master is closed (the slave, still open in the IOC,
 *                   is hung up by the kernel) and LINK is removed. The simulator's bytes are
 *                   dropped while it is away, as a real line drops them.
 *         back      the device comes back: a NEW pseudo-terminal (another number than the last
 *                   one), LINK made again and pointing to it.
 *         state     present|away, the slave's name, bytes simulator->IOC, IOC->simulator,
 *                   how many times the device came back
 *         waitbyte  answers when the next byte from the simulator has been passed on
 *         ioc       the IOC process (comm "mist2" in this container): pid, CPU ticks
 *                   (utime+stime from /proc/<pid>/stat), ticks per second, open descriptors
 *         run ARG...  starts one program in this container (ARGs split at spaces; T43: the
 *                   plug watch run by dash), its output into /tmp/run.out, its signals as a
 *                   program started from a terminal has them (INT and TERM not ignored).
 *                   Answers "ok run <pid>", or "error ..." while the last one still runs
 *         kill SIG  sends the signal (a number) to it: "ok kill"
 *         wait      "running", or "exit <code>" / "signal <number>" once it has ended
 *         output    its output so far, line by line, then a line "."
 *   ptybridge --probe
 *       E2: what a read, a write, a poll, a tcsetattr and a new open return on a slave whose
 *       master has been closed. Printed, one line each.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <poll.h>
#include <pty.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>
#include <netinet/in.h>
#include <netinet/tcp.h>

static double now(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

/* ---------------------------------------------------------------- the probe (E2) */

static void show(const char *what, long ret, int err, double dt)
{
    printf("%-58s -> %ld%s%s (%.3f s)\n", what, ret, ret < 0 ? " " : "",
           ret < 0 ? strerror(err) : "", dt);
}

static int probe(void)
{
    int master, slave, fd;
    char name[64], buf[64];
    struct termios t;
    struct pollfd p;
    double t0;
    long r;

    if (openpty(&master, &slave, name, NULL, NULL) < 0) { perror("openpty"); return 1; }
    tcgetattr(slave, &t);
    cfmakeraw(&t);
    tcsetattr(slave, TCSANOW, &t);
    /* the IOC's open (drvAsynSerialPort.c, connectIt): O_RDWR|O_NOCTTY|O_NONBLOCK */
    fd = open(name, O_RDWR | O_NOCTTY | O_NONBLOCK);
    if (fd < 0) { perror("open slave"); return 1; }
    close(slave);
    tcgetattr(fd, &t);
    t.c_cc[VMIN] = 0;                         /* asyn's setting for a read timeout of 1 s */
    t.c_cc[VTIME] = 11;
    tcsetattr(fd, TCSANOW, &t);
    printf("slave %s opened as the IOC opens it\n", name);

    t0 = now(); r = read(fd, buf, sizeof buf);
    show("master open: read, O_NONBLOCK", r, errno, now() - t0);

    close(master);
    printf("master closed\n");

    t0 = now(); r = read(fd, buf, sizeof buf);
    show("read, O_NONBLOCK (asyn's poll, timeout 0)", r, errno, now() - t0);
    t0 = now(); r = read(fd, buf, sizeof buf);
    show("read, O_NONBLOCK, again", r, errno, now() - t0);
    t0 = now(); r = fcntl(fd, F_SETFL, 0);
    show("fcntl F_SETFL 0 (blocking, asyn's switch)", r, errno, now() - t0);
    t0 = now(); r = read(fd, buf, sizeof buf);
    show("read, blocking (termios VMIN 0 VTIME 11 set before)", r, errno, now() - t0);
    t0 = now(); r = write(fd, "?", 1);
    show("write 1 byte", r, errno, now() - t0);
    p.fd = fd; p.events = POLLIN | POLLOUT; p.revents = 0;
    t0 = now(); r = poll(&p, 1, 1000);
    show("poll POLLIN|POLLOUT, 1 s", r, errno, now() - t0);
    printf("    revents 0x%x:%s%s%s%s%s\n", p.revents,
           p.revents & POLLIN ? " POLLIN" : "", p.revents & POLLOUT ? " POLLOUT" : "",
           p.revents & POLLERR ? " POLLERR" : "", p.revents & POLLHUP ? " POLLHUP" : "",
           p.revents & POLLNVAL ? " POLLNVAL" : "");
    t0 = now(); r = tcgetattr(fd, &t);
    show("tcgetattr", r, errno, now() - t0);
    t0 = now(); r = tcsetattr(fd, TCSANOW, &t);
    show("tcsetattr (asyn: at a change of the read timeout)", r, errno, now() - t0);
    t0 = now(); r = tcflush(fd, TCIOFLUSH);
    show("tcflush", r, errno, now() - t0);
    t0 = now(); r = open(name, O_RDWR | O_NOCTTY | O_NONBLOCK);
    show("open the slave's name again", r, errno, now() - t0);
    if (r >= 0) close((int)r);
    close(fd);
    return 0;
}

/* ---------------------------------------------------------------- the bridge */

static const char *link_name, *sim_host, *sim_port;
static int master = -1, keep_slave = -1, sim = -1, ctl_listen = -1, ctl = -1;
static char slave_name[64] = "", last_name[64] = "";
static unsigned long to_ioc, to_sim, returns;
static int waiting_byte;
static double rate, tokens, last_tick;        /* pacing: bytes per second, allowance, time */
static char pend[65536];                      /* simulator's bytes not yet handed to the IOC */
static size_t pend_len;
static double next_sim_try;

static void logf_(const char *fmt, const char *a)
{
    time_t t = time(NULL);
    char ts[32];
    strftime(ts, sizeof ts, "%H:%M:%S", localtime(&t));
    printf("%s ptybridge %s: ", ts, link_name);
    printf(fmt, a);
    printf("\n");
    fflush(stdout);
}

static int make_pty(void)
{
    int m, s, m2, s2;
    char name[64], name2[64];
    struct termios t;

    if (openpty(&m, &s, name, NULL, NULL) < 0) return -1;
    if (strcmp(name, last_name) == 0) {        /* the same number again: take the next one */
        if (openpty(&m2, &s2, name2, NULL, NULL) < 0) return -1;
        close(m); close(s);
        m = m2; s = s2; strcpy(name, name2);
    }
    tcgetattr(s, &t);
    cfmakeraw(&t);                            /* no echo before the IOC sets its own modes */
    tcsetattr(s, TCSANOW, &t);
    fcntl(m, F_SETFL, O_NONBLOCK);
    fcntl(m, F_SETFD, FD_CLOEXEC);
    fcntl(s, F_SETFD, FD_CLOEXEC);
    master = m;
    keep_slave = s;                           /* so the master never reads EIO while the IOC
                                                 has the slave closed (a re-opening) */
    strcpy(slave_name, name);
    strcpy(last_name, name);

    char tmp[512];
    snprintf(tmp, sizeof tmp, "%s.new", link_name);
    unlink(tmp);
    if (symlink(name, tmp) < 0 || rename(tmp, link_name) < 0) return -1;
    return 0;
}

static void go_away(void)
{
    if (master < 0) return;
    unlink(link_name);
    close(master);
    close(keep_slave);
    master = keep_slave = -1;
    slave_name[0] = 0;
    pend_len = 0;
}

static void sim_connect(void)
{
    struct addrinfo hints, *res;
    int fd, one = 1;

    if (now() < next_sim_try) return;
    next_sim_try = now() + 1.0;
    memset(&hints, 0, sizeof hints);
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(sim_host, sim_port, &hints, &res) != 0) return;
    fd = socket(res->ai_family, res->ai_socktype | SOCK_CLOEXEC, 0);
    if (fd >= 0 && connect(fd, res->ai_addr, res->ai_addrlen) == 0) {
        setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
        sim = fd;
        logf_("connected to the simulator%s", "");
    } else if (fd >= 0) {
        close(fd);
    }
    freeaddrinfo(res);
}

static void reply(const char *text)
{
    if (ctl < 0) return;
    if (write(ctl, text, strlen(text)) < 0 || write(ctl, "\n", 1) < 0) {
        close(ctl);
        ctl = -1;
    }
}

static void ioc_info(char *out, size_t n)
{
    DIR *d = opendir("/proc");
    struct dirent *e;
    char path[300], buf[1024];
    long pid = 0;

    while (d && (e = readdir(d))) {
        long p = strtol(e->d_name, NULL, 10);
        FILE *f;
        if (p <= 0) continue;
        snprintf(path, sizeof path, "/proc/%ld/comm", p);
        if (!(f = fopen(path, "r"))) continue;
        if (fgets(buf, sizeof buf, f) && strcmp(buf, "mist2\n") == 0) pid = p;
        fclose(f);
    }
    if (d) closedir(d);
    if (!pid) { snprintf(out, n, "no ioc"); return; }

    unsigned long ut = 0, st = 0;
    snprintf(path, sizeof path, "/proc/%ld/stat", pid);
    FILE *f = fopen(path, "r");
    if (f) {
        if (fgets(buf, sizeof buf, f)) {
            char *p = strrchr(buf, ')');      /* fields after the name: 3 state ... 14 utime 15 stime */
            if (p) sscanf(p + 2, "%*c %*d %*d %*d %*d %*d %*u %*u %*u %*u %*u %lu %lu", &ut, &st);
        }
        fclose(f);
    }
    int fds = 0;
    snprintf(path, sizeof path, "/proc/%ld/fd", pid);
    d = opendir(path);
    while (d && (e = readdir(d))) if (e->d_name[0] != '.') fds++;
    if (d) closedir(d);
    snprintf(out, n, "pid=%ld ticks=%lu hz=%ld fds=%d", pid, ut + st, sysconf(_SC_CLK_TCK), fds);
}

/* ---------------------------------------------------------------- one program (T43) */

static pid_t run_pid;
static int run_status, run_ended;
#define RUN_OUT "/tmp/run.out"

static void run_start(char *args, char *out, size_t n)
{
    char *argv[32];
    int argc = 0;
    if (run_pid && !run_ended) { snprintf(out, n, "error the last program still runs"); return; }
    for (char *a = strtok(args, " "); a && argc < 31; a = strtok(NULL, " ")) argv[argc++] = a;
    argv[argc] = NULL;
    if (argc == 0) { snprintf(out, n, "error run what"); return; }
    pid_t pid = fork();
    if (pid < 0) { snprintf(out, n, "error fork"); return; }
    if (pid == 0) {
        sigset_t none;
        sigemptyset(&none);
        sigprocmask(SIG_SETMASK, &none, NULL);
        signal(SIGINT, SIG_DFL);              /* ioc-pre.sh started this bridge with "&": a */
        signal(SIGQUIT, SIG_DFL);             /* shell ignores INT and QUIT in such a job, and */
        signal(SIGPIPE, SIG_DFL);             /* a shell started with INT ignored cannot trap it */
        int in = open("/dev/null", O_RDONLY);
        int o = open(RUN_OUT, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (in < 0 || o < 0) _exit(126);
        dup2(in, 0); dup2(o, 1); dup2(o, 2);
        execvp(argv[0], argv);
        _exit(127);
    }
    run_pid = pid;
    run_ended = 0;
    snprintf(out, n, "ok run %ld", (long)pid);
}

static void run_wait(char *out, size_t n)
{
    if (!run_pid) { snprintf(out, n, "error nothing started"); return; }
    if (!run_ended && waitpid(run_pid, &run_status, WNOHANG) == run_pid) run_ended = 1;
    if (!run_ended) snprintf(out, n, "running");
    else if (WIFEXITED(run_status)) snprintf(out, n, "exit %d", WEXITSTATUS(run_status));
    else snprintf(out, n, "signal %d", WTERMSIG(run_status));
}

static void run_output(void)
{
    char buf[1024];
    FILE *f = fopen(RUN_OUT, "r");
    while (f && fgets(buf, sizeof buf, f)) {
        buf[strcspn(buf, "\n")] = 0;
        reply(buf);
    }
    if (f) fclose(f);
    reply(".");
}

static void command(char *line)
{
    char out[512];
    line[strcspn(line, "\r\n")] = 0;
    if (strcmp(line, "away") == 0) {
        go_away();
        logf_("away%s", "");
        reply("ok away");
    } else if (strcmp(line, "back") == 0) {
        if (master < 0) {
            if (make_pty() < 0) { reply("error back"); return; }
            returns++;
            logf_("back as %s", slave_name);
        }
        snprintf(out, sizeof out, "ok back %s", slave_name);
        reply(out);
    } else if (strcmp(line, "state") == 0) {
        snprintf(out, sizeof out, "%s %s to_ioc=%lu to_sim=%lu returns=%lu",
                 master >= 0 ? "present" : "away", master >= 0 ? slave_name : "-",
                 to_ioc, to_sim, returns);
        reply(out);
    } else if (strcmp(line, "waitbyte") == 0) {
        waiting_byte = 1;                     /* answered when a byte has been passed on */
    } else if (strcmp(line, "ioc") == 0) {
        ioc_info(out, sizeof out);
        reply(out);
    } else if (strncmp(line, "run ", 4) == 0) {
        run_start(line + 4, out, sizeof out);
        reply(out);
    } else if (strncmp(line, "kill ", 5) == 0) {
        if (run_pid && !run_ended && kill(run_pid, atoi(line + 5)) == 0) reply("ok kill");
        else reply("error kill");
    } else if (strcmp(line, "wait") == 0) {
        run_wait(out, sizeof out);
        reply(out);
    } else if (strcmp(line, "output") == 0) {
        run_output();
    } else {
        reply("error unknown command");
    }
}

static int bridge(void)
{
    struct sockaddr_in a;
    int one = 1;
    char buf[4096], line[256];
    size_t linelen = 0;

    signal(SIGPIPE, SIG_IGN);
    ctl_listen = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
    setsockopt(ctl_listen, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = htons(atoi(getenv("CTLPORT")));
    if (bind(ctl_listen, (struct sockaddr *)&a, sizeof a) < 0 || listen(ctl_listen, 4) < 0) {
        perror("control port");
        return 1;
    }
    if (make_pty() < 0) { perror("pty"); return 1; }
    logf_("present as %s", slave_name);

    for (;;) {
        struct pollfd p[4];
        int n = 0, ip_sim = -1, ip_m = -1, ip_l, ip_c = -1;
        if (sim < 0) sim_connect();
        if (sim >= 0) { p[n].fd = sim; p[n].events = POLLIN; ip_sim = n++; }
        if (master >= 0) { p[n].fd = master; p[n].events = POLLIN; ip_m = n++; }
        p[n].fd = ctl_listen; p[n].events = POLLIN; ip_l = n++;
        if (ctl >= 0) { p[n].fd = ctl; p[n].events = POLLIN; ip_c = n++; }
        for (int i = 0; i < n; i++) p[i].revents = 0;
        if (poll(p, n, pend_len ? 5 : 200) < 0) continue;

        double t = now();                     /* the line's rate: hand on what is due */
        tokens += (t - last_tick) * rate;
        last_tick = t;
        if (tokens > 16) tokens = 16;
        if (pend_len == 0) tokens = tokens > 1 ? 1 : tokens;
        if (master >= 0 && pend_len && tokens >= 1) {
            ssize_t w = write(master, pend, (size_t)tokens < pend_len ? (size_t)tokens : pend_len);
            if (w > 0) {
                to_ioc += w;
                tokens -= w;
                memmove(pend, pend + w, pend_len - w);
                pend_len -= w;
                if (waiting_byte) { waiting_byte = 0; reply("ok byte"); }
            } else if (w < 0 && errno == EAGAIN) {
                pend_len = 0;                 /* full buffer: the bytes are lost */
            }
        }

        if (ip_sim >= 0 && p[ip_sim].revents) {
            ssize_t r = read(sim, buf, sizeof buf);
            if (r <= 0) {
                close(sim); sim = -1;
                logf_("simulator closed%s", "");
            } else if (master >= 0) {         /* away: the bytes are lost */
                size_t k = (size_t)r < sizeof pend - pend_len ? (size_t)r : sizeof pend - pend_len;
                memcpy(pend + pend_len, buf, k);
                pend_len += k;
            }
        }
        if (ip_m >= 0 && p[ip_m].revents) {
            ssize_t r = read(master, buf, sizeof buf);
            if (r > 0) {
                to_sim += r;
                if (sim >= 0 && write(sim, buf, r) < 0) { close(sim); sim = -1; }
            }
        }
        if (p[ip_l].revents) {
            int c = accept4(ctl_listen, NULL, NULL, SOCK_CLOEXEC);
            if (c >= 0) {
                if (ctl >= 0) close(ctl);
                ctl = c; linelen = 0; waiting_byte = 0;
            }
        }
        if (ip_c >= 0 && p[ip_c].revents) {
            ssize_t r = read(ctl, line + linelen, sizeof line - 1 - linelen);
            if (r <= 0) { close(ctl); ctl = -1; waiting_byte = 0; continue; }
            linelen += r;
            line[linelen] = 0;
            char *nl;
            while (ctl >= 0 && (nl = strchr(line, '\n'))) {
                *nl = 0;
                command(line);
                memmove(line, nl + 1, strlen(nl + 1) + 1);
                linelen = strlen(line);
            }
            if (linelen >= sizeof line - 1) linelen = 0;
        }
    }
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "--probe") == 0) return probe();
    if (argc != 6) {
        fprintf(stderr, "usage: ptybridge LINK SIMHOST SIMPORT CTLPORT BAUD | ptybridge --probe\n");
        return 2;
    }
    /* started from a shell that the IOC's container runs: keep no descriptor but 0, 1, 2 */
    for (int fd = 3; fd < 1024; fd++) close(fd);
    link_name = argv[1]; sim_host = argv[2]; sim_port = argv[3];
    setenv("CTLPORT", argv[4], 1);
    rate = atof(argv[5]) / 10.0;
    last_tick = now();
    setvbuf(stdout, NULL, _IOLBF, 0);
    return bridge();
}
