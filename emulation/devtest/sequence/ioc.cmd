# ioc.cmd of the sequence case (T39): sequence.db as the rack IOC loads it, and soft records in
# place of the PVs the vacuum start names (standin.db of this case), so that the service runs
# its repository configuration against them
dbLoadRecords("$(MIST2_DB)/sequence.db", "P=SEQ-VACSTART")
dbLoadRecords("$(CASE_DIR)/standin.db")
