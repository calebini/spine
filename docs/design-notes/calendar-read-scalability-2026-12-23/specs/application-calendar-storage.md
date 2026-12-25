# Historical SQL fixture for the 2026-12-23 calendar experiment

**Evidence only, not a specification or migration.** These are the four
DDL blocks for the earlier publication-key experiment. The historical
[probe](../plans.py) reads this relative path from its working directory.
See [reproduction instructions](../../calendar-read-scalability.md#repeat-the-query-experiment).
The [current design](../../../../specs/application-calendar-storage.md)
no longer uses the publication key or preparation tables.

```sql
CREATE TABLE calendar_projection (
  singleton INTEGER PRIMARY KEY CHECK(singleton=1),
  format INTEGER NOT NULL CHECK(format=1),
  incarnation TEXT NOT NULL CHECK(length(incarnation)=32 AND incarnation NOT GLOB '*[^0-9a-f]*'),
  published INTEGER NOT NULL CHECK(published>=0)
);

CREATE TABLE calendar_owner_stamp (
  owner_kind TEXT NOT NULL CHECK(owner_kind IN ('subject','subject_group')),
  owner_id TEXT NOT NULL,
  generation INTEGER NOT NULL CHECK(generation>=1),
  PRIMARY KEY(owner_kind,owner_id)
) WITHOUT ROWID;
```

```sql
CREATE TABLE calendar_item (
  item_id TEXT PRIMARY KEY NOT NULL REFERENCES item_access_owners(item_id)
    DEFERRABLE INITIALLY DEFERRED,
  item_version INTEGER NOT NULL CHECK(item_version>=1),
  owner_kind TEXT NOT NULL,
  owner_id TEXT NOT NULL,
  owner_revision INTEGER NOT NULL CHECK(owner_revision>=1),
  lane TEXT NOT NULL CHECK(lane IN ('live','terminal','excluded')),
  class TEXT NOT NULL CHECK(class IN ('excluded','undated','evaluate','stable')),
  pin_key TEXT NOT NULL,
  basis TEXT,
  lo INTEGER,
  hi INTEGER,
  FOREIGN KEY(item_id,item_version) REFERENCES coordination_item_versions(item_id,version)
    DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY(owner_kind,owner_id) REFERENCES calendar_owner_stamp(owner_kind,owner_id)
    DEFERRABLE INITIALLY DEFERRED,
  CHECK((lane='excluded')=(class='excluded')),
  CHECK(pin_key='' OR (length(pin_key)=64 AND pin_key NOT GLOB '*[^0-9a-f]*')),
  CHECK((class!='stable' AND pin_key='' AND basis IS NULL AND lo IS NULL AND hi IS NULL)
     OR (class='stable' AND basis IS NOT NULL AND lo IS NOT NULL AND hi IS NOT NULL
         AND lo>=0 AND hi>=lo AND
         ((basis='utc' AND hi<315537897600)
          OR (basis='civil' AND pin_key!='' AND lo<hi AND hi<3652059))))
) WITHOUT ROWID;

CREATE INDEX calendar_start ON calendar_item
  (owner_kind,owner_id,lane,pin_key,basis,lo,item_id,hi) WHERE class='stable';
CREATE INDEX calendar_evaluate ON calendar_item
  (owner_kind,owner_id,lane,item_id) WHERE class='evaluate';

CREATE TABLE calendar_zone_set (
  owner_kind TEXT NOT NULL,
  owner_id TEXT NOT NULL,
  lane TEXT NOT NULL CHECK(lane IN ('live','terminal')),
  pin_key TEXT NOT NULL CHECK(length(pin_key)=64 AND pin_key NOT GLOB '*[^0-9a-f]*'),
  pins BLOB NOT NULL CHECK(length(pins) BETWEEN 1 AND 4096),
  uses INTEGER NOT NULL CHECK(uses>=1),
  PRIMARY KEY(owner_kind,owner_id,lane,pin_key),
  FOREIGN KEY(owner_kind,owner_id) REFERENCES calendar_owner_stamp(owner_kind,owner_id)
    DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID;

CREATE TABLE calendar_cover (
  owner_kind TEXT NOT NULL,
  owner_id TEXT NOT NULL,
  lane TEXT NOT NULL CHECK(lane IN ('live','terminal')),
  pin_key TEXT NOT NULL,
  basis TEXT NOT NULL CHECK(basis IN ('utc','civil')),
  level INTEGER NOT NULL CHECK(level BETWEEN 0 AND 38),
  block INTEGER NOT NULL CHECK(block>=0),
  item_id TEXT NOT NULL REFERENCES calendar_item(item_id) DEFERRABLE INITIALLY DEFERRED,
  PRIMARY KEY(owner_kind,owner_id,lane,pin_key,basis,level,block,item_id),
  CHECK(block<(CASE basis WHEN 'utc' THEN 315537897600 ELSE 3652059 END >> level)),
  CHECK(basis!='civil' OR level<=21)
) WITHOUT ROWID;
CREATE INDEX calendar_cover_item ON calendar_cover(item_id);
```

```sql
CREATE TABLE calendar_neighbor (
  root_id TEXT NOT NULL,
  owner_kind TEXT NOT NULL CHECK(owner_kind IN ('subject','subject_group')),
  owner_id TEXT NOT NULL,
  side TEXT NOT NULL CHECK(side IN ('out','in')),
  publication INTEGER NOT NULL CHECK(publication>=0),
  opposite_id TEXT NOT NULL,
  owner_revision INTEGER NOT NULL CHECK(owner_revision>=1),
  relation_id TEXT NOT NULL REFERENCES coordination_item_relations(relation_id)
    DEFERRABLE INITIALLY DEFERRED,
  PRIMARY KEY(root_id,owner_kind,owner_id,side,publication,opposite_id,relation_id),
  UNIQUE(relation_id,side)
) WITHOUT ROWID;

CREATE INDEX calendar_neighbor_publication ON calendar_neighbor(publication,relation_id,side);
CREATE INDEX calendar_bare_reverse ON coordination_item_relations
  (target_item_id,source_item_id,relation_id,relation_type)
  WHERE relation_status='active' AND (metadata_json IS NULL OR metadata_json='{}');

CREATE INDEX calendar_seed_source ON recurrence_sets
  (source_item_id,seed_anchor_id,recurrence_set_id);
CREATE INDEX calendar_event_seed ON event_details(item_id,start_anchor_id);
CREATE INDEX calendar_task_seed ON task_details(item_id,due_anchor_id);
```

```sql
CREATE TABLE calendar_build (
  singleton INTEGER PRIMARY KEY CHECK(singleton=1),
  ticket TEXT NOT NULL CHECK(length(ticket)=32 AND ticket NOT GLOB '*[^0-9a-f]*'),
  publication INTEGER NOT NULL CHECK(publication>0),
  phase TEXT NOT NULL CHECK(phase IN ('building','discarding'))
);
CREATE TABLE calendar_build_seek (
  item_id TEXT NOT NULL REFERENCES coordination_items(item_id),
  side TEXT NOT NULL CHECK(side IN ('out','in')),
  owner_kind TEXT NOT NULL CHECK(owner_kind IN ('subject','subject_group')),
  owner_id TEXT NOT NULL,
  last_root TEXT,
  last_relation TEXT,
  stop_root TEXT,
  stop_relation TEXT,
  done INTEGER NOT NULL CHECK(done IN (0,1)),
  PRIMARY KEY(item_id,side),
  CHECK((last_root IS NULL)=(last_relation IS NULL)),
  CHECK((stop_root IS NULL)=(stop_relation IS NULL)),
  CHECK(stop_root IS NOT NULL OR done=1)
) WITHOUT ROWID;
```
