SELECT a.*
FROM filedata a
join (select filename, file_size, count(*)
from filedata
Group by filename, file_size
having count(*) > 1) b
ON a.filename = b.filename
AND a.file_size = b.file_size
ORDER BY a.filename