-- The installer owns the transaction, copies and checks both tables, and
-- restores their attached objects. Keep the existing positional column order.
CREATE TABLE access_grants (
  grant_id TEXT PRIMARY KEY,
  current_revision INTEGER NOT NULL CHECK (current_revision >= 1),
  resource_kind TEXT NOT NULL CHECK (resource_kind IN (
    'item','item_archetype','notification_profile','facet_schema',
    'notification_rendering_definition','subject_timezone_preferences'
  )),
  resource_id TEXT NOT NULL,
  resource_owner_revision INTEGER NOT NULL CHECK (resource_owner_revision >= 1),
  grantee_kind TEXT NOT NULL CHECK (grantee_kind IN ('subject','subject_group')),
  grantee_subject_id TEXT REFERENCES subjects(subject_id),
  grantee_group_id TEXT REFERENCES subject_groups(group_id),
  status TEXT NOT NULL CHECK (status IN ('active','revoked')),
  starts_at_utc TEXT NOT NULL,
  ends_at_utc TEXT,
  created_by_command_id TEXT NOT NULL,
  grantor_subject_id TEXT NOT NULL REFERENCES subjects(subject_id),
  CHECK (ends_at_utc IS NULL OR ends_at_utc > starts_at_utc),
  CHECK ((grantee_kind='subject' AND grantee_subject_id IS NOT NULL AND grantee_group_id IS NULL)
      OR (grantee_kind='subject_group' AND grantee_group_id IS NOT NULL AND grantee_subject_id IS NULL)),
  CHECK (resource_kind NOT IN ('facet_schema','notification_rendering_definition','subject_timezone_preferences')
      OR resource_owner_revision=1),
  CHECK (resource_kind!='subject_timezone_preferences' OR
      (grant_id IS NOT NULL AND grantee_kind='subject' AND
       ((status='active' AND current_revision=1) OR (status='revoked' AND current_revision=2)))),
  FOREIGN KEY (grant_id,current_revision) REFERENCES access_grant_revisions(grant_id,revision) DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE access_grant_operations (
  grant_id TEXT NOT NULL REFERENCES access_grants(grant_id),
  revision INTEGER NOT NULL,
  operation TEXT NOT NULL CHECK (operation IN ('item.read','item.edit','catalog.read','catalog.use','subject_timezone.use')),
  PRIMARY KEY(grant_id,revision,operation),
  FOREIGN KEY(grant_id,revision) REFERENCES access_grant_revisions(grant_id,revision) DEFERRABLE INITIALLY DEFERRED
);

-- A grant can predate any stored preference. Keep its exact resource ID
-- even after revocation, without preventing a status or kind change.
CREATE TRIGGER timezone_resource_delete BEFORE DELETE ON subjects
WHEN EXISTS (SELECT 1 FROM access_grants WHERE resource_kind='subject_timezone_preferences' AND resource_id=OLD.subject_id)
BEGIN SELECT RAISE(ABORT,'timezone grant retains resource'); END;
CREATE TRIGGER timezone_resource_rekey BEFORE UPDATE OF subject_id ON subjects
WHEN NEW.subject_id IS NOT OLD.subject_id
 AND EXISTS (SELECT 1 FROM access_grants WHERE resource_kind='subject_timezone_preferences' AND resource_id=OLD.subject_id)
BEGIN SELECT RAISE(ABORT,'timezone grant retains resource'); END;
CREATE TRIGGER timezone_grant_insert BEFORE INSERT ON access_grants
WHEN NEW.resource_kind='subject_timezone_preferences'
  OR EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id AND resource_kind='subject_timezone_preferences')
BEGIN
  SELECT RAISE(ABORT,'invalid timezone grant') WHERE NEW.status!='active'
    OR EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id)
    -- A revision can otherwise precede its root through the deferred FK,
    -- defeating the operation-set seal by declaring a different kind first.
    OR EXISTS (SELECT 1 FROM access_grant_revisions WHERE grant_id=NEW.grant_id)
    OR EXISTS (SELECT 1 FROM access_grant_operations WHERE grant_id=NEW.grant_id)
    OR NOT EXISTS (SELECT 1 FROM subjects WHERE subject_id=NEW.resource_id AND subject_kind='person' AND status='active')
    OR NOT EXISTS (SELECT 1 FROM subjects WHERE subject_id=NEW.grantee_subject_id AND status='active');
END;
CREATE TRIGGER timezone_grant_update BEFORE UPDATE ON access_grants
WHEN OLD.resource_kind='subject_timezone_preferences' OR NEW.resource_kind='subject_timezone_preferences'
BEGIN
  SELECT RAISE(ABORT,'timezone grant can only be revoked') WHERE OLD.status!='active' OR NEW.status!='revoked'
    OR NOT EXISTS (SELECT 1 FROM access_grant_revisions WHERE grant_id=OLD.grant_id AND revision=OLD.current_revision)
    OR (OLD.grant_id,OLD.resource_kind,OLD.resource_id,OLD.resource_owner_revision,
        OLD.grantee_kind,OLD.grantee_subject_id,OLD.grantee_group_id,OLD.starts_at_utc,
        OLD.ends_at_utc,OLD.created_by_command_id,OLD.grantor_subject_id)
    IS NOT (NEW.grant_id,NEW.resource_kind,NEW.resource_id,NEW.resource_owner_revision,
        NEW.grantee_kind,NEW.grantee_subject_id,NEW.grantee_group_id,NEW.starts_at_utc,
        NEW.ends_at_utc,NEW.created_by_command_id,NEW.grantor_subject_id);
END;
CREATE TRIGGER timezone_grant_delete BEFORE DELETE ON access_grants
WHEN OLD.resource_kind='subject_timezone_preferences'
BEGIN SELECT RAISE(ABORT,'timezone grant is retained'); END;

-- Provisioning inserts the operation before history. Once history is
-- recorded even an empty operation set (revocation) is sealed.
CREATE TRIGGER timezone_operation_insert BEFORE INSERT ON access_grant_operations
WHEN NEW.operation='subject_timezone.use'
  OR EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id AND resource_kind='subject_timezone_preferences')
BEGIN
  SELECT RAISE(ABORT,'invalid timezone operation') WHERE NEW.operation!='subject_timezone.use'
    OR NOT EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id
       AND resource_kind='subject_timezone_preferences' AND current_revision=NEW.revision AND status='active')
    OR EXISTS (SELECT 1 FROM access_grant_revisions WHERE grant_id=NEW.grant_id AND revision=NEW.revision);
END;
CREATE TRIGGER timezone_operation_update BEFORE UPDATE ON access_grant_operations
WHEN OLD.operation='subject_timezone.use' OR NEW.operation='subject_timezone.use'
  OR EXISTS (SELECT 1 FROM access_grants WHERE grant_id IN (OLD.grant_id,NEW.grant_id)
             AND resource_kind='subject_timezone_preferences')
BEGIN SELECT RAISE(ABORT,'timezone operation is immutable'); END;
CREATE TRIGGER timezone_operation_delete BEFORE DELETE ON access_grant_operations
WHEN OLD.operation='subject_timezone.use'
BEGIN SELECT RAISE(ABORT,'timezone operation is immutable'); END;
CREATE TRIGGER timezone_grant_revision_insert BEFORE INSERT ON access_grant_revisions
WHEN NEW.resource_kind='subject_timezone_preferences'
  OR EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id AND resource_kind='subject_timezone_preferences')
BEGIN
  SELECT RAISE(ABORT,'invalid timezone grant revision') WHERE
    EXISTS (SELECT 1 FROM access_grant_revisions WHERE grant_id=NEW.grant_id AND revision=NEW.revision)
    OR NOT EXISTS (SELECT 1 FROM access_grants g WHERE g.grant_id=NEW.grant_id
      AND (g.current_revision,g.status,g.resource_kind,g.resource_id,g.resource_owner_revision,
        g.grantee_kind,g.grantee_subject_id,g.grantee_group_id,g.starts_at_utc,
        g.ends_at_utc,g.created_by_command_id,g.grantor_subject_id)
      IS (NEW.revision,NEW.status,NEW.resource_kind,NEW.resource_id,NEW.resource_owner_revision,
        NEW.grantee_kind,NEW.grantee_subject_id,NEW.grantee_group_id,NEW.starts_at_utc,
        NEW.ends_at_utc,NEW.created_by_command_id,NEW.grantor_subject_id))
    OR (SELECT count(*) FROM access_grant_operations WHERE grant_id=NEW.grant_id AND revision=NEW.revision)
      != (NEW.status='active')
    OR EXISTS (SELECT 1 FROM access_grant_operations WHERE grant_id=NEW.grant_id AND revision=NEW.revision
               AND operation!='subject_timezone.use');
END;
