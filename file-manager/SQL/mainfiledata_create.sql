create table if not exists filedata (
	file_id integer primary key,
	file_type TEXT,
	pathname TEXT NOT NULL,
	filename TEXT,
	file_extension TEXT,
	file_size integer,
	created TEXT,
	modified TEXT,
	accessed TEXT
)