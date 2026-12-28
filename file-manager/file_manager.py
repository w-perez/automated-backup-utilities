import ntpath
import datetime
import os
import sqlite3

from stat import S_ISREG, S_ISDIR
from log_file import LogFile
from pathlib import Path

class FileManager:

    def __init__(self, database_file):
        self.database_file = database_file
        self.conn = sqlite3.connect(database_file)
        self.cur = self.conn.cursor()
        
        # Set up log files
        script_name = Path(os.path.basename(__file__)).stem
        script_dir = Path(os.path.dirname(__file__))
        db_log_file = "{}\\logs\\{}_{}.txt".format(script_dir, script_name, database_file)
        error_log_file = "{}\\logs\\{}_{}.txt".format(script_dir, script_name, database_file + "_errors")
        self.dbLog = LogFile(db_log_file)
        self.errorLog = LogFile(error_log_file)
        
    def create_file_data_table(self):
        with open(os.getcwd() + '\\SQL\\mainfiledata_create.sql', 'r') as f:
            create_query = f.read()
            
        self.exec_query(create_query)
        
    def delete_file_data_table(self):
        self.exec_query("drop table filedata")
        self.conn.commit()
            
    def exec_query(self, query):
        self.cur.execute(query)
        rows = self.cur.fetchall()
        return rows
    
    def exec_update_query(self, query):
        self.cur.execute(query)
        self.conn.commit()
    
    def rollback(self):
        self.conn.rollback()
        
    def close(self):
        self.cur.close()
        self.conn.close()   

    def insert_file_data(self, root_dir):
        for file in os.listdir(root_dir):
            pathname = os.path.join(root_dir, file)
            
            print(pathname.encode('utf-8'))
            try:
                mode = os.stat(pathname).st_mode
                if S_ISDIR(mode):
                    self.insert_file_data(pathname)
                elif S_ISREG(mode):
                    filename = ntpath.basename(pathname)
                    filebase, extension = os.path.splitext(filename)
                    extension = extension.replace(".", "")
                    size = os.stat(pathname).st_size
                    created = datetime.datetime.fromtimestamp(os.stat(pathname).st_ctime).isoformat()
                    modified = datetime.datetime.fromtimestamp(os.stat(pathname).st_mtime).isoformat() if os.stat(pathname).st_mtime > 0 else os.stat(pathname).st_mtime
                    accessed = datetime.datetime.fromtimestamp(os.stat(pathname).st_atime).isoformat()
                    
                    # String handling for apostrophes to prevent errors in queries
                    pathname = pathname.replace("\'", "_APOS_")
                    filename = filename.replace("\'", "_APOS_")
                    
                    print(filename)
                    print(extension)
                    print(size)
                    print(created)
                    print(modified)
                    print(accessed)
                    print("*************************************************")
                    self.cur.execute("INSERT INTO filedata(pathname,filename,file_extension,file_size,created,modified,accessed) VALUES('{}','{}','{}',{},'{}','{}','{}')"
                                     .format(pathname, filename, extension, size, created, modified, accessed))
                    self.conn.commit()
                    
                else:
                    # Unknown file type, print a message
                    msg = "=" * 30 + "\n"
                    msg += "Skipping {}\n".format(pathname)
                    msg += "=" * 30 + "\n"
                    self.dbLog.write_text(msg)
            except Exception as inst:
                msg = "*" * 30 + "\n"
                msg += str(type(inst))
                msg += str(inst)
                msg += pathname + "\n"
                msg += str(inst) + "\n"
                msg += "*" * 30 + "\n"
                self.errorLog.write_text(msg)