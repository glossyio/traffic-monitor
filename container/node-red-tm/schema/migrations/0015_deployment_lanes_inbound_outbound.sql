-- Three of the street's facts on a deployment take the radar's words, inbound and outbound: inbound is traffic coming
-- toward the unit (the radar's ^/+), outbound traffic going away from it (^/-).
--
--   lanes_inbound    lanes coming toward the unit; 0 to 3 (INTEGER). Radars. Was lanes_toward.
--   lanes_outbound   lanes going away from the unit; 0 to 3 (INTEGER). Radars. Was lanes_away.
--   inbound_side     the side the inbound traffic is on, near or far (TEXT). Radars. Was toward_side.
--
-- Each column keeps its type and its place in the table. No row is rewritten, and every value is kept.

ALTER TABLE deployment RENAME COLUMN lanes_toward TO lanes_inbound;
ALTER TABLE deployment RENAME COLUMN lanes_away TO lanes_outbound;
ALTER TABLE deployment RENAME COLUMN toward_side TO inbound_side;
