-- No migration by command prefix. A marked conversion and its attribution
-- form a pair; only the forward reference may be unresolved until commit.
CREATE TABLE trusted_agent_timezone_links (
  command_receipt_id TEXT NOT NULL PRIMARY KEY REFERENCES subject_timezone_resolutions(command_receipt_id),
  command_id TEXT NOT NULL UNIQUE REFERENCES command_receipts(command_id),
  attribution_json TEXT NOT NULL CHECK (typeof(attribution_json)='text' AND json_valid(attribution_json))
) WITHOUT ROWID;

ALTER TABLE subject_timezone_resolutions ADD COLUMN agent_link_receipt_id TEXT
  REFERENCES trusted_agent_timezone_links(command_receipt_id) DEFERRABLE INITIALLY DEFERRED
  CHECK (agent_link_receipt_id IS NULL OR agent_link_receipt_id=command_receipt_id);

CREATE TABLE trusted_agent_timezone_messages (
  integration_ref TEXT NOT NULL,
  conversation_ref TEXT NOT NULL,
  message_ref TEXT NOT NULL,
  command_receipt_id TEXT NOT NULL REFERENCES trusted_agent_timezone_links(command_receipt_id),
  role TEXT NOT NULL CHECK (role IN ('origin','confirmation')),
  PRIMARY KEY (integration_ref,conversation_ref,message_ref),
  UNIQUE (command_receipt_id,role)
) WITHOUT ROWID;

-- Guard every candidate key even for INSERT OR REPLACE with recursive
-- triggers disabled. Neither relation has an independent rowid key.
CREATE TRIGGER trusted_agent_timezone_links_insert BEFORE INSERT ON trusted_agent_timezone_links
BEGIN
  SELECT RAISE(ABORT,'immutable agent attribution') WHERE EXISTS (
    SELECT 1 FROM trusted_agent_timezone_links
    WHERE command_receipt_id=NEW.command_receipt_id OR command_id=NEW.command_id);
  SELECT RAISE(ABORT,'invalid agent attribution') WHERE NOT EXISTS (
    SELECT 1 FROM subject_timezone_resolutions r JOIN command_receipts c USING(command_receipt_id)
    WHERE r.command_receipt_id=NEW.command_receipt_id AND r.agent_link_receipt_id=r.command_receipt_id
      AND r.item_version=1 AND c.item_id=r.item_id AND c.command='schedule.create'
      AND c.command_id=NEW.command_id
      AND c.command_receipt_id=json_extract(NEW.attribution_json,'$.command_receipt_id')
      AND c.command_id=json_extract(NEW.attribution_json,'$.command_id')
      AND c.actor_subject_id=json_extract(NEW.attribution_json,'$.actor_subject_id')
      AND c.actor_subject_id=json_extract(NEW.attribution_json,'$.executor_subject_id')
      AND c.semantic_facts_hash=json_extract(NEW.attribution_json,'$.semantic_facts_hash'))
    OR EXISTS (SELECT 1 FROM web_receipt_links
               WHERE command_receipt_id=NEW.command_receipt_id OR command_id=NEW.command_id);
END;
CREATE TRIGGER trusted_agent_timezone_links_update BEFORE UPDATE ON trusted_agent_timezone_links
BEGIN SELECT RAISE(ABORT,'immutable agent attribution'); END;
CREATE TRIGGER trusted_agent_timezone_links_delete BEFORE DELETE ON trusted_agent_timezone_links
BEGIN SELECT RAISE(ABORT,'immutable agent attribution'); END;

CREATE TRIGGER trusted_agent_timezone_messages_insert BEFORE INSERT ON trusted_agent_timezone_messages
BEGIN
  SELECT RAISE(ABORT,'immutable agent message') WHERE EXISTS (
    SELECT 1 FROM trusted_agent_timezone_messages
    WHERE (integration_ref,conversation_ref,message_ref)=(NEW.integration_ref,NEW.conversation_ref,NEW.message_ref)
       OR (command_receipt_id,role)=(NEW.command_receipt_id,NEW.role));
  SELECT RAISE(ABORT,'unexpected confirmation') WHERE NEW.role='confirmation' AND NOT EXISTS (
    SELECT 1 FROM trusted_agent_timezone_links WHERE command_receipt_id=NEW.command_receipt_id
      AND json_type(attribution_json,'$.confirmation')='object');
END;
CREATE TRIGGER trusted_agent_timezone_messages_update BEFORE UPDATE ON trusted_agent_timezone_messages
BEGIN SELECT RAISE(ABORT,'immutable agent message'); END;
CREATE TRIGGER trusted_agent_timezone_messages_delete BEFORE DELETE ON trusted_agent_timezone_messages
BEGIN SELECT RAISE(ABORT,'immutable agent message'); END;

-- Insert the complete claim set in the very same statement as the link.
-- A collision on either observation aborts that statement, including origin.
CREATE TRIGGER trusted_agent_timezone_claims AFTER INSERT ON trusted_agent_timezone_links
BEGIN
  INSERT INTO trusted_agent_timezone_messages
    VALUES (json_extract(NEW.attribution_json,'$.initiator.origin.integration_ref'),
            json_extract(NEW.attribution_json,'$.initiator.origin.conversation_ref'),
            json_extract(NEW.attribution_json,'$.initiator.origin.message_ref'),NEW.command_receipt_id,'origin');
  INSERT INTO trusted_agent_timezone_messages
    SELECT json_extract(NEW.attribution_json,'$.confirmation.observation.integration_ref'),
           json_extract(NEW.attribution_json,'$.confirmation.observation.conversation_ref'),
           json_extract(NEW.attribution_json,'$.confirmation.observation.message_ref'),NEW.command_receipt_id,'confirmation'
    WHERE json_type(NEW.attribution_json,'$.confirmation')='object';
END;

CREATE TRIGGER trusted_agent_timezone_web_insert BEFORE INSERT ON web_receipt_links
WHEN EXISTS (SELECT 1 FROM trusted_agent_timezone_links
             WHERE command_receipt_id=NEW.command_receipt_id OR command_id=NEW.command_id)
BEGIN SELECT RAISE(ABORT,'incompatible receipt lane'); END;
CREATE TRIGGER trusted_agent_timezone_web_update BEFORE UPDATE OF command_receipt_id,command_id ON web_receipt_links
WHEN EXISTS (SELECT 1 FROM trusted_agent_timezone_links
             WHERE command_receipt_id=NEW.command_receipt_id OR command_id=NEW.command_id)
BEGIN SELECT RAISE(ABORT,'incompatible receipt lane'); END;
