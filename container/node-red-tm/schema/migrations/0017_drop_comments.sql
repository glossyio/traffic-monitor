-- The comment form on the Data export page is gone, and its table goes with it.
-- secure_delete overwrites the dropped rows, so the notes' text doesn't stay in the file's free pages.
-- A SQLite build may or may not have it on by default.
PRAGMA secure_delete = ON;
DROP TABLE IF EXISTS comments;
