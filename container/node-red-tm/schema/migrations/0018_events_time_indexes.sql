-- Indexes on the events table's times.
--
-- Without them, every query for a stretch of time reads the whole table: today's counts, today's
-- car speeds, and the 5-minute, hourly, and daily charts, which all run again for each event that
-- is counted, and the Movements page. With them, each reads only its own stretch: the counts and
-- the charts by frame_time, Movements by start_time. Building them reads the whole table once for
-- each, and they are small beside it.
--
-- This migration changes no row. On a card too full to build the indexes the device records as
-- before without them; each start of Node-RED tries again, which makes the start longer, and the
-- Status page reports the database schema as behind until they are built.

CREATE INDEX IF NOT EXISTS index_events_frame_time ON events(frame_time);
CREATE INDEX IF NOT EXISTS index_events_start_time ON events(start_time);
