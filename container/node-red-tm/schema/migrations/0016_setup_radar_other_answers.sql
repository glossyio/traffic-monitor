-- The rest of what a radar answered about itself and its settings, in the radar's setup history.
--
-- setup_radar gains other_answers: text that holds one JSON object, whose keys are fixed names, each from one of the
-- radar's answers to its setup's questions (its hardware revision, build, frequency, speed and magnitude limits,
-- direction setting, FFT and sampling settings, output settings, and so on). A key the radar didn't answer is absent,
-- never null or 0, and the column is NULL when the radar answered none of them. The eight answers that are columns
-- are not repeated in it. Rows from before this migration have it NULL.
--
-- events_with_setup gains radar_other_answers, the column of the radar row in force, after the radar's columns.
--
-- This migration adds one column, and recreates the view with every column it had, in the same order, and then the
-- new one.

ALTER TABLE setup_radar ADD COLUMN other_answers TEXT;

DROP VIEW events_with_setup;

CREATE VIEW events_with_setup AS
SELECT e.*,
    d.id AS setup_device_id,
    d.tm_version AS setup_tm_version,
    d.tm_commit AS setup_tm_commit,
    d.schema_version AS setup_schema_version,
    d.frigate_version AS setup_frigate_version,
    d.unit_system AS setup_unit_system,
    d.detector AS setup_detector,
    d.model_id AS setup_model_id,
    d.model_file AS setup_model_file,
    d.model_sha256 AS setup_model_sha256,
    d.model_kind AS setup_model_kind,
    d.model_title AS setup_model_title,
    d.model_trained_at AS setup_model_trained_at,
    d.model_base AS setup_model_base,
    d.model_type AS setup_model_type,
    d.model_width AS setup_model_width,
    d.model_height AS setup_model_height,
    d.labels_available AS setup_labels_available,
    c.id AS setup_camera_id,
    c.detect_width AS camera_detect_width,
    c.detect_height AS camera_detect_height,
    c.detect_fps AS camera_detect_fps,
    c.stationary_threshold AS camera_stationary_threshold,
    c.stationary_interval AS camera_stationary_interval,
    c.lens_hfov AS camera_lens_hfov,
    c.labels_tracked AS camera_labels_tracked,
    c.thresholds AS camera_thresholds,
    c.zones AS camera_zones,
    c.masks AS camera_masks,
    c.profile AS camera_profile,
    r.id AS setup_radar_id,
    r.part_number AS radar_part_number,
    r.firmware_version AS radar_firmware_version,
    r.cosine_inbound_deg AS radar_cosine_inbound_deg,
    r.cosine_outbound_deg AS radar_cosine_outbound_deg,
    r.speed_unit AS radar_speed_unit,
    r.sampling_rate AS radar_sampling_rate,
    r.speed_min AS radar_speed_min,
    r.magnitude_min AS radar_magnitude_min,
    r.other_answers AS radar_other_answers
FROM events e
LEFT JOIN setup_device d ON d.id = (
    SELECT s.id FROM setup_device s
    WHERE s.started <= e.start_time * 1000 AND (s.ended IS NULL OR s.ended > e.start_time * 1000)
    ORDER BY s.started DESC, s.id DESC LIMIT 1)
LEFT JOIN setup_camera c ON c.id = (
    SELECT s.id FROM setup_camera s
    WHERE s.camera = e.camera AND s.started <= e.start_time * 1000
        AND (s.ended IS NULL OR s.ended > e.start_time * 1000)
    ORDER BY s.started DESC, s.id DESC LIMIT 1)
LEFT JOIN setup_radar r ON r.id = (
    SELECT s.id FROM setup_radar s
    WHERE s.radar = e.radarName AND s.started <= e.start_time * 1000
        AND (s.ended IS NULL OR s.ended > e.start_time * 1000)
    ORDER BY s.started DESC, s.id DESC LIMIT 1);
