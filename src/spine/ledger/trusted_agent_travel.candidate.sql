CREATE TABLE access_grants (
  grant_id TEXT PRIMARY KEY,
  current_revision INTEGER NOT NULL CHECK (current_revision >= 1),
  resource_kind TEXT NOT NULL CHECK (resource_kind IN (
    'item','item_archetype','notification_profile','facet_schema',
    'notification_rendering_definition','subject_timezone_preferences','subject_group_travel_periods'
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
  CHECK (resource_kind NOT IN ('facet_schema','notification_rendering_definition','subject_timezone_preferences','subject_group_travel_periods')
      OR resource_owner_revision=1),
  CHECK (resource_kind NOT IN ('subject_timezone_preferences','subject_group_travel_periods') OR
      (grant_id IS NOT NULL AND grantee_kind='subject' AND
       ((status='active' AND current_revision=1) OR (status='revoked' AND current_revision=2)))),
  FOREIGN KEY (grant_id,current_revision) REFERENCES access_grant_revisions(grant_id,revision) DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE access_grant_operations (
  grant_id TEXT NOT NULL REFERENCES access_grants(grant_id),
  revision INTEGER NOT NULL,
  operation TEXT NOT NULL CHECK (operation IN ('item.read','item.edit','catalog.read','catalog.use','subject_timezone.use','subject_timezone.travel.manage')),
  PRIMARY KEY(grant_id,revision,operation),
  FOREIGN KEY(grant_id,revision) REFERENCES access_grant_revisions(grant_id,revision) DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE subject_timezone_audit (
        audit_id TEXT NOT NULL PRIMARY KEY,
        command_receipt_id TEXT NOT NULL UNIQUE REFERENCES command_receipts(command_receipt_id),
        subject_id TEXT NOT NULL REFERENCES subjects(subject_id),
        actor_subject_id TEXT NOT NULL REFERENCES subjects(subject_id),
        authority TEXT NOT NULL CHECK (authority IN ('trusted_operator','trusted_agent_travel') OR
            (authority = 'self' AND actor_subject_id = subject_id)),
        action_timestamp_utc TEXT NOT NULL,
        before_revision INTEGER NOT NULL CHECK (typeof(before_revision) = 'integer' AND before_revision >= 0),
        after_revision INTEGER NOT NULL CHECK (typeof(after_revision) = 'integer'
            AND after_revision IN (before_revision, before_revision + 1)),
        change_json TEXT NOT NULL,
        travel_link_receipt_id TEXT REFERENCES trusted_agent_travel_links(command_receipt_id) DEFERRABLE INITIALLY DEFERRED,
        CHECK ((authority != 'trusted_agent_travel' AND travel_link_receipt_id IS NULL) OR
               (authority = 'trusted_agent_travel' AND travel_link_receipt_id IS NOT NULL
                AND travel_link_receipt_id = command_receipt_id AND json_valid(change_json)
                AND COALESCE(json_extract(change_json,'$.kind') IN ('add_period','correct_period','withdraw_period'),0)))
    );

CREATE TABLE trusted_agent_travel_links (
    command_receipt_id TEXT NOT NULL PRIMARY KEY REFERENCES subject_timezone_audit(command_receipt_id),
    command_id TEXT NOT NULL UNIQUE REFERENCES command_receipts(command_id),
    receipt_ref TEXT NOT NULL UNIQUE CHECK (typeof(receipt_ref)='text'),
    evidence_json TEXT NOT NULL CHECK (typeof(evidence_json)='text' AND json_valid(evidence_json))
) WITHOUT ROWID;

CREATE TABLE trusted_agent_timezone_messages (
    integration_ref TEXT NOT NULL,
    conversation_ref TEXT NOT NULL,
    message_ref TEXT NOT NULL,
    command_receipt_id TEXT NOT NULL REFERENCES command_receipts(command_receipt_id),
    role TEXT NOT NULL CHECK (role IN ('origin','confirmation')),
    schedule_receipt_id TEXT REFERENCES trusted_agent_timezone_links(command_receipt_id),
    travel_receipt_id TEXT REFERENCES trusted_agent_travel_links(command_receipt_id),
    PRIMARY KEY (integration_ref,conversation_ref,message_ref),
    UNIQUE (command_receipt_id,role),
    CHECK ((schedule_receipt_id IS command_receipt_id AND travel_receipt_id IS NULL)
        OR (travel_receipt_id IS command_receipt_id AND schedule_receipt_id IS NULL))
) WITHOUT ROWID;

CREATE TRIGGER travel_group_delete BEFORE DELETE ON subject_groups
WHEN EXISTS (SELECT 1 FROM access_grants WHERE resource_kind='subject_group_travel_periods' AND resource_id=OLD.group_id)
BEGIN SELECT RAISE(ABORT,'travel grant retains group'); END;

CREATE TRIGGER travel_group_insert BEFORE INSERT ON subject_groups
WHEN EXISTS (SELECT 1 FROM access_grants WHERE resource_kind='subject_group_travel_periods' AND resource_id IN (NEW.group_id,(SELECT group_id FROM subject_groups WHERE rowid=NEW.rowid)))
BEGIN SELECT RAISE(ABORT,'travel grant retains group'); END;

CREATE TRIGGER travel_group_update BEFORE UPDATE ON subject_groups
WHEN (NEW.group_id IS NOT OLD.group_id AND EXISTS (SELECT 1 FROM access_grants WHERE resource_kind='subject_group_travel_periods' AND resource_id IN (OLD.group_id,NEW.group_id)))
  OR (NEW.rowid!=OLD.rowid AND EXISTS (SELECT 1 FROM access_grants WHERE resource_kind='subject_group_travel_periods' AND resource_id=(SELECT group_id FROM subject_groups WHERE rowid=NEW.rowid)))
BEGIN SELECT RAISE(ABORT,'travel grant retains group'); END;

CREATE TRIGGER travel_grant_insert BEFORE INSERT ON access_grants
WHEN NEW.resource_kind='subject_group_travel_periods' OR EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id AND resource_kind='subject_group_travel_periods') OR EXISTS (SELECT 1 FROM access_grants WHERE rowid=NEW.rowid AND resource_kind='subject_group_travel_periods')
BEGIN
  SELECT RAISE(ABORT,'invalid travel grant') WHERE NEW.status!='active' OR EXISTS (SELECT 1 FROM access_grants WHERE rowid=NEW.rowid AND resource_kind='subject_group_travel_periods')
    OR typeof(NEW.grant_id)!='text' OR typeof(NEW.resource_id)!='text' OR typeof(NEW.grantee_subject_id)!='text'
    OR EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id)
    OR EXISTS (SELECT 1 FROM access_grant_revisions WHERE grant_id=NEW.grant_id)
    OR EXISTS (SELECT 1 FROM access_grant_operations WHERE grant_id=NEW.grant_id)
    OR NOT EXISTS (SELECT 1 FROM subject_groups JOIN adopted_access_groups USING(group_id)
                   WHERE group_id=NEW.resource_id AND status='active')
    OR NOT EXISTS (SELECT 1 FROM subjects WHERE subject_id=NEW.grantee_subject_id AND subject_kind='agent' AND status='active');
END;

CREATE TRIGGER travel_grant_update BEFORE UPDATE ON access_grants
WHEN OLD.resource_kind='subject_group_travel_periods' OR NEW.resource_kind='subject_group_travel_periods' OR EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id AND resource_kind='subject_group_travel_periods') OR EXISTS (SELECT 1 FROM access_grants WHERE rowid=NEW.rowid AND resource_kind='subject_group_travel_periods')
BEGIN
  SELECT RAISE(ABORT,'travel grant can only be revoked')
    WHERE OLD.resource_kind!='subject_group_travel_periods' OR OLD.status!='active' OR NEW.status!='revoked'
       OR OLD.rowid!=NEW.rowid OR (OLD.grant_id,OLD.resource_kind,OLD.resource_id,OLD.resource_owner_revision,OLD.grantee_kind,OLD.grantee_subject_id,OLD.grantee_group_id,OLD.starts_at_utc,OLD.ends_at_utc,OLD.created_by_command_id,OLD.grantor_subject_id) IS NOT (NEW.grant_id,NEW.resource_kind,NEW.resource_id,NEW.resource_owner_revision,NEW.grantee_kind,NEW.grantee_subject_id,NEW.grantee_group_id,NEW.starts_at_utc,NEW.ends_at_utc,NEW.created_by_command_id,NEW.grantor_subject_id)
       OR NOT EXISTS (SELECT 1 FROM access_grant_revisions WHERE grant_id=OLD.grant_id AND revision=1);
END;

CREATE TRIGGER travel_grant_delete BEFORE DELETE ON access_grants
WHEN OLD.resource_kind='subject_group_travel_periods'
BEGIN SELECT RAISE(ABORT,'travel grant is retained'); END;

CREATE TRIGGER travel_operation_insert BEFORE INSERT ON access_grant_operations
WHEN NEW.operation='subject_timezone.travel.manage' OR EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id AND resource_kind='subject_group_travel_periods') OR EXISTS (SELECT 1 FROM access_grant_operations WHERE rowid=NEW.rowid AND operation='subject_timezone.travel.manage')
BEGIN
  SELECT RAISE(ABORT,'invalid travel operation') WHERE NEW.operation!='subject_timezone.travel.manage' OR EXISTS (SELECT 1 FROM access_grant_operations WHERE rowid=NEW.rowid AND operation='subject_timezone.travel.manage')
    OR NOT EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id AND resource_kind='subject_group_travel_periods'
                   AND current_revision=NEW.revision AND status='active')
    OR EXISTS (SELECT 1 FROM access_grant_revisions WHERE grant_id=NEW.grant_id AND revision=NEW.revision)
    OR EXISTS (SELECT 1 FROM access_grant_operations WHERE grant_id=NEW.grant_id AND revision=NEW.revision);
END;

CREATE TRIGGER travel_operation_update BEFORE UPDATE ON access_grant_operations
WHEN OLD.operation='subject_timezone.travel.manage' OR NEW.operation='subject_timezone.travel.manage' OR EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id AND resource_kind='subject_group_travel_periods') OR EXISTS (SELECT 1 FROM access_grant_operations WHERE rowid=NEW.rowid AND operation='subject_timezone.travel.manage')
BEGIN SELECT RAISE(ABORT,'travel operation is immutable'); END;

CREATE TRIGGER travel_operation_delete BEFORE DELETE ON access_grant_operations
WHEN OLD.operation='subject_timezone.travel.manage'
BEGIN SELECT RAISE(ABORT,'travel operation is immutable'); END;

CREATE TRIGGER travel_revision_insert BEFORE INSERT ON access_grant_revisions
BEGIN
  SELECT RAISE(ABORT,'immutable travel revision')
    WHERE EXISTS (SELECT 1 FROM access_grant_revisions WHERE rowid=NEW.rowid AND resource_kind='subject_group_travel_periods');
  SELECT RAISE(ABORT,'invalid travel revision') WHERE (NEW.resource_kind='subject_group_travel_periods' OR EXISTS (SELECT 1 FROM access_grants WHERE grant_id=NEW.grant_id AND resource_kind='subject_group_travel_periods')) AND (
    EXISTS (SELECT 1 FROM access_grant_revisions WHERE grant_id=NEW.grant_id AND revision=NEW.revision)
    OR NOT EXISTS (SELECT 1 FROM access_grants g WHERE g.grant_id=NEW.grant_id
                   AND (g.current_revision,g.status)=(NEW.revision,NEW.status) AND (g.grant_id,g.resource_kind,g.resource_id,g.resource_owner_revision,g.grantee_kind,g.grantee_subject_id,g.grantee_group_id,g.starts_at_utc,g.ends_at_utc,g.created_by_command_id,g.grantor_subject_id) IS (NEW.grant_id,NEW.resource_kind,NEW.resource_id,NEW.resource_owner_revision,NEW.grantee_kind,NEW.grantee_subject_id,NEW.grantee_group_id,NEW.starts_at_utc,NEW.ends_at_utc,NEW.created_by_command_id,NEW.grantor_subject_id))
    OR (SELECT count(*) FROM access_grant_operations WHERE grant_id=NEW.grant_id AND revision=NEW.revision)
       != (NEW.status='active')
    OR EXISTS (SELECT 1 FROM access_grant_operations WHERE grant_id=NEW.grant_id AND revision=NEW.revision
               AND operation!='subject_timezone.travel.manage'));
END;

CREATE TRIGGER travel_audit_insert BEFORE INSERT ON subject_timezone_audit
    BEGIN
      SELECT RAISE(ABORT,'immutable audit rowid') WHERE EXISTS (SELECT 1 FROM subject_timezone_audit WHERE rowid=NEW.rowid);
      SELECT RAISE(ABORT,'invalid audit receipt') WHERE NOT EXISTS (
        SELECT 1 FROM command_receipts c WHERE c.command_receipt_id=NEW.command_receipt_id
          AND c.actor_subject_id=NEW.actor_subject_id AND c.action_timestamp_utc=NEW.action_timestamp_utc
          AND c.command=CASE WHEN NEW.authority='trusted_agent_travel'
                             THEN 'subject_timezone.travel.change' ELSE 'subject_timezone.update' END);
    END;

CREATE TRIGGER travel_link_insert BEFORE INSERT ON trusted_agent_travel_links
    BEGIN
      SELECT RAISE(ABORT,'immutable travel link') WHERE EXISTS (
        SELECT 1 FROM trusted_agent_travel_links
        WHERE command_receipt_id=NEW.command_receipt_id OR command_id=NEW.command_id OR receipt_ref=NEW.receipt_ref);
      SELECT RAISE(ABORT,'invalid travel link') WHERE NOT EXISTS (
        SELECT 1 FROM subject_timezone_audit a JOIN command_receipts c USING(command_receipt_id)
        WHERE a.command_receipt_id=NEW.command_receipt_id AND a.travel_link_receipt_id=NEW.command_receipt_id
          AND c.command_id=NEW.command_id AND c.command='subject_timezone.travel.change'
          AND c.item_id IS NULL AND c.target_version IS NULL
          AND c.command_receipt_id=json_extract(NEW.evidence_json,'$.command_receipt_id')
          AND c.command_id=json_extract(NEW.evidence_json,'$.proposal.command_id')
          AND NEW.receipt_ref=json_extract(NEW.evidence_json,'$.receipt_ref')
          AND c.semantic_facts_hash=json_extract(NEW.evidence_json,'$.semantic_facts_hash')
          AND c.actor_subject_id=json_extract(NEW.evidence_json,'$.actor_subject_id')
          AND c.actor_subject_id=json_extract(NEW.evidence_json,'$.executor_subject_id')
          AND a.audit_id=json_extract(NEW.evidence_json,'$.audit_id')
          AND a.subject_id=json_extract(NEW.evidence_json,'$.proposal.request.target_subject_id')
          AND a.after_revision=json_extract(NEW.evidence_json,'$.revision')
          AND json_extract(a.change_json,'$.kind')=json_extract(NEW.evidence_json,'$.proposal.request.instruction.kind'))
        OR EXISTS (SELECT 1 FROM subject_timezone_resolutions WHERE command_receipt_id=NEW.command_receipt_id)
        OR EXISTS (SELECT 1 FROM web_receipt_links WHERE command_receipt_id=NEW.command_receipt_id OR command_id=NEW.command_id);
    END;

CREATE TRIGGER travel_link_update BEFORE UPDATE ON trusted_agent_travel_links
            BEGIN SELECT RAISE(ABORT,'immutable travel link'); END;

CREATE TRIGGER travel_link_delete BEFORE DELETE ON trusted_agent_travel_links
            BEGIN SELECT RAISE(ABORT,'immutable travel link'); END;

CREATE TRIGGER travel_web_insert BEFORE INSERT ON web_receipt_links
        WHEN EXISTS (SELECT 1 FROM trusted_agent_travel_links
                     WHERE command_receipt_id=NEW.command_receipt_id OR command_id=NEW.command_id)
        BEGIN SELECT RAISE(ABORT,'incompatible receipt lane'); END;

CREATE TRIGGER travel_web_update BEFORE UPDATE ON web_receipt_links
        WHEN EXISTS (SELECT 1 FROM trusted_agent_travel_links
                     WHERE command_receipt_id=NEW.command_receipt_id OR command_id=NEW.command_id)
        BEGIN SELECT RAISE(ABORT,'incompatible receipt lane'); END;

CREATE TRIGGER travel_resolution_insert BEFORE INSERT ON subject_timezone_resolutions
        WHEN EXISTS (SELECT 1 FROM subject_timezone_audit WHERE travel_link_receipt_id=NEW.command_receipt_id)
        BEGIN SELECT RAISE(ABORT,'incompatible receipt lane'); END;

CREATE TRIGGER trusted_agent_timezone_claims AFTER INSERT ON trusted_agent_timezone_links BEGIN INSERT INTO trusted_agent_timezone_messages
                SELECT json_extract(NEW.attribution_json,'$.initiator.origin.integration_ref'),
                       json_extract(NEW.attribution_json,'$.initiator.origin.conversation_ref'),
                       json_extract(NEW.attribution_json,'$.initiator.origin.message_ref'),NEW.command_receipt_id,'origin',NEW.command_receipt_id,NULL; INSERT INTO trusted_agent_timezone_messages
                SELECT json_extract(NEW.attribution_json,'$.confirmation.observation.integration_ref'),
                       json_extract(NEW.attribution_json,'$.confirmation.observation.conversation_ref'),
                       json_extract(NEW.attribution_json,'$.confirmation.observation.message_ref'),NEW.command_receipt_id,'confirmation',NEW.command_receipt_id,NULL WHERE json_type(NEW.attribution_json,'$.confirmation')='object'; END;

CREATE TRIGGER trusted_agent_travel_claims AFTER INSERT ON trusted_agent_travel_links BEGIN INSERT INTO trusted_agent_timezone_messages
                SELECT json_extract(NEW.evidence_json,'$.proposal.request.admission.observation.integration_ref'),
                       json_extract(NEW.evidence_json,'$.proposal.request.admission.observation.conversation_ref'),
                       json_extract(NEW.evidence_json,'$.proposal.request.admission.observation.message_ref'),NEW.command_receipt_id,'origin',NULL,NEW.command_receipt_id; INSERT INTO trusted_agent_timezone_messages
                SELECT json_extract(NEW.evidence_json,'$.approval.admission.observation.integration_ref'),
                       json_extract(NEW.evidence_json,'$.approval.admission.observation.conversation_ref'),
                       json_extract(NEW.evidence_json,'$.approval.admission.observation.message_ref'),NEW.command_receipt_id,'confirmation',NULL,NEW.command_receipt_id; END;

CREATE TRIGGER trusted_agent_timezone_messages_insert BEFORE INSERT ON trusted_agent_timezone_messages
    BEGIN
      SELECT RAISE(ABORT,'immutable shared message') WHERE EXISTS (
        SELECT 1 FROM trusted_agent_timezone_messages
        WHERE (integration_ref,conversation_ref,message_ref)=(NEW.integration_ref,NEW.conversation_ref,NEW.message_ref)
           OR (command_receipt_id,role)=(NEW.command_receipt_id,NEW.role));
      SELECT RAISE(ABORT,'unexpected confirmation') WHERE NEW.role='confirmation' AND NEW.schedule_receipt_id IS NOT NULL
        AND NOT EXISTS (SELECT 1 FROM trusted_agent_timezone_links WHERE command_receipt_id=NEW.schedule_receipt_id
                        AND json_type(attribution_json,'$.confirmation')='object');
    END;
