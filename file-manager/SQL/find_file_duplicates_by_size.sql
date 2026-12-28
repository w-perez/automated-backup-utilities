SELECT a.pathname, a.file_size
FROM filedata a
join (select filename, file_size, count(*)
from filedata
Group by file_size, filename
having count(*) > 1) b
ON a.filename <> b.filename
AND a.file_size = b.file_size
ORDER BY a.file_size desc