-- Derived Calendar v2 read indexes (ADR 0009).
CREATE TABLE calendar_item (
  item_id TEXT PRIMARY KEY NOT NULL REFERENCES item_access_owners(item_id)
    DEFERRABLE INITIALLY DEFERRED,
  item_version INTEGER NOT NULL CHECK(typeof(item_version)='integer' AND item_version>=1),
  owner_kind TEXT NOT NULL CHECK(owner_kind IN ('subject','subject_group')),
  owner_id TEXT NOT NULL,
  owner_revision INTEGER NOT NULL CHECK(typeof(owner_revision)='integer' AND owner_revision>=1),
  lane TEXT NOT NULL CHECK(lane IN ('live','terminal','excluded')),
  class TEXT NOT NULL CHECK(class IN ('excluded','undated','evaluate','stable')),
  pin_key TEXT NOT NULL,
  basis TEXT,
  lo INTEGER CHECK(lo IS NULL OR typeof(lo)='integer'),
  hi INTEGER CHECK(hi IS NULL OR typeof(hi)='integer'),
  FOREIGN KEY(item_id,item_version) REFERENCES coordination_item_versions(item_id,version)
    DEFERRABLE INITIALLY DEFERRED,
  CHECK((lane='excluded')=(class='excluded')),
  CHECK(pin_key='' OR (length(pin_key)=64 AND pin_key NOT GLOB '*[^0-9a-f]*')),
  CHECK((class!='stable' AND pin_key='' AND basis IS NULL AND lo IS NULL AND hi IS NULL)
     OR (class='stable' AND basis IS NOT NULL AND lo IS NOT NULL AND hi IS NOT NULL
         AND lo>=0 AND hi>=lo AND
         ((basis='utc' AND hi<315537897600)
          OR (basis='civil' AND pin_key!='' AND lo<hi AND hi<3652059))))
);

CREATE INDEX calendar_start ON calendar_item
  (owner_kind,owner_id,lane,pin_key,basis,lo,item_id,hi) WHERE class='stable';
CREATE INDEX calendar_evaluate ON calendar_item
  (owner_kind,owner_id,lane,item_id) WHERE class='evaluate';

CREATE TABLE calendar_zone_set (
  owner_kind TEXT NOT NULL CHECK(owner_kind IN ('subject','subject_group')),
  owner_id TEXT NOT NULL,
  lane TEXT NOT NULL CHECK(lane IN ('live','terminal')),
  pin_key TEXT NOT NULL CHECK(length(pin_key)=64 AND pin_key NOT GLOB '*[^0-9a-f]*'),
  pins BLOB NOT NULL CHECK(length(pins) BETWEEN 1 AND 4096),
  uses INTEGER NOT NULL CHECK(typeof(uses)='integer' AND uses>=1),
  PRIMARY KEY(owner_kind,owner_id,lane,pin_key)
);

CREATE TABLE calendar_cover (
  owner_kind TEXT NOT NULL,
  owner_id TEXT NOT NULL,
  lane TEXT NOT NULL CHECK(lane IN ('live','terminal')),
  pin_key TEXT NOT NULL,
  basis TEXT NOT NULL CHECK(basis IN ('utc','civil')),
  level INTEGER NOT NULL CHECK(typeof(level)='integer' AND level BETWEEN 0 AND 38),
  block INTEGER NOT NULL CHECK(typeof(block)='integer' AND block>=0),
  item_id TEXT NOT NULL REFERENCES calendar_item(item_id) DEFERRABLE INITIALLY DEFERRED,
  PRIMARY KEY(owner_kind,owner_id,lane,pin_key,basis,level,block,item_id),
  CHECK(block<(CASE basis WHEN 'utc' THEN 315537897600 ELSE 3652059 END >> level)),
  CHECK(basis!='civil' OR level<=21)
);

CREATE INDEX calendar_cover_item ON calendar_cover(item_id);

CREATE TABLE calendar_neighbor (
  root_id TEXT NOT NULL,
  owner_kind TEXT NOT NULL CHECK(owner_kind IN ('subject','subject_group')),
  owner_id TEXT NOT NULL,
  side TEXT NOT NULL CHECK(side IN ('out','in')),
  opposite_id TEXT NOT NULL,
  owner_revision INTEGER NOT NULL CHECK(typeof(owner_revision)='integer' AND owner_revision>=1),
  relation_id TEXT NOT NULL REFERENCES coordination_item_relations(relation_id)
    DEFERRABLE INITIALLY DEFERRED,
  PRIMARY KEY(root_id,owner_kind,owner_id,side,opposite_id,relation_id),
  UNIQUE(relation_id,side)
);

CREATE INDEX calendar_seed_source ON recurrence_sets
  (source_item_id,seed_anchor_id,recurrence_set_id);
CREATE INDEX calendar_event_seed ON event_details(item_id,start_anchor_id);
CREATE INDEX calendar_task_seed ON task_details(item_id,due_anchor_id);
