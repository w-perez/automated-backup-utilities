select filename, file_size, count(*)
from filedata
Group by filename, file_size
having count(*) > 1
