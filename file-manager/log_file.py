import os
import datetime
import shutil
import glob
from pathlib import Path

class LogFile:
    
    def __init__(self, file_path, print_to_console = False, delete_old_logs = False):
        
        self.file_path = file_path
        print(self.file_path)
        self.base_file_name = Path(file_path).stem
        self.print_to_console = print_to_console
        
        if(delete_old_logs):
            self.clear_logs()
        
        # Save prior file if it exists using the current timestamp
        if os.path.exists(file_path):
            timestamp = datetime.datetime.today().isoformat().replace(':', '_')
            copy_path = self.file_path.replace(self.base_file_name, self.base_file_name + '_' + timestamp)
            shutil.copy(self.file_path, copy_path)
            
        # Ensure that file is empty
        with open(file_path, 'w') as f:
            f.write("")

    def clear_logs(self):
        glob_pattern = self.file_path.replace(self.base_file_name, self.base_file_name + '*')
        print(glob_pattern)
        for file in glob.glob(glob_pattern):
            print(file)
            os.remove(file)
            
    def write_text(self, text):
        with open(self.file_path, "a") as f:
            if(self.print_to_console):
                print(text)
            f.write(text) 
