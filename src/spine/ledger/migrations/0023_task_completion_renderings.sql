-- Additive: timed v1/v2 rendering evidence and every old attempt stay untouched.
CREATE INDEX work_instances_finite_eligible_due_idx
ON work_instances(eligible_at_utc,work_instance_id,next_attempt_at_utc)
WHERE status='eligible' AND target_anchor_role IS NOT 'task_lifecycle';
CREATE TABLE task_completion_renderings (
  notification_rendering_id TEXT PRIMARY KEY NOT NULL,
  attempt_id TEXT NOT NULL UNIQUE REFERENCES side_effect_attempts(attempt_id),
  work_instance_id TEXT NOT NULL REFERENCES work_instances(work_instance_id),
  notification_opportunity_id TEXT NOT NULL,
  notification_intent_id TEXT NOT NULL,
  item_id TEXT NOT NULL,
  rendered_item_version INTEGER NOT NULL CHECK (rendered_item_version >= 1),
  rendering_contract TEXT NOT NULL CHECK (rendering_contract='spine.notification-rendering.task-lifecycle.v1'),
  rendering_profile TEXT NOT NULL CHECK (rendering_profile='spine.notification-rendering.title-only.v1'),
  input_normalization_version TEXT NOT NULL CHECK (input_normalization_version='spine.notification-rendering.task-lifecycle-input.v1'),
  canonical_json_version TEXT NOT NULL CHECK (canonical_json_version='spine.canonical-json.v1'),
  rendering_input_hash TEXT NOT NULL CHECK (length(rendering_input_hash)=64 AND rendering_input_hash NOT GLOB '*[^0-9a-f]*'),
  rendered_content_hash TEXT NOT NULL CHECK (length(rendered_content_hash)=64 AND rendered_content_hash NOT GLOB '*[^0-9a-f]*'),
  body_text TEXT NOT NULL CHECK (length(body_text) BETWEEN 1 AND 1024),
  phrase_kind TEXT NOT NULL CHECK (phrase_kind='task_title'),
  attempted_at_utc TEXT NOT NULL,
  eligible_at_utc TEXT NOT NULL,
  source_input_json TEXT NOT NULL,
  phrase_facts_json TEXT NOT NULL CHECK (phrase_facts_json='{}'),
  created_at_utc TEXT NOT NULL CHECK (created_at_utc=attempted_at_utc),
  FOREIGN KEY (item_id,rendered_item_version) REFERENCES coordination_item_versions(item_id,version)
);
CREATE TRIGGER task_completion_rendering_bind BEFORE INSERT ON task_completion_renderings
WHEN NOT EXISTS (
  SELECT 1 FROM side_effect_attempts a JOIN work_instances w USING(work_instance_id)
  JOIN coordination_items i ON i.item_id=w.item_id
  WHERE a.attempt_id=NEW.attempt_id AND a.attempt_status='started'
    AND a.attempted_at_utc=NEW.attempted_at_utc AND w.work_instance_id=NEW.work_instance_id
    AND a.item_id=NEW.item_id AND w.item_id=NEW.item_id AND i.item_type='task'
    AND i.current_version=NEW.rendered_item_version AND w.target_anchor_role='task_lifecycle'
    AND w.work_origin_policy_id IS NOT NULL AND w.notification_opportunity_id=NEW.notification_opportunity_id
    AND w.notification_intent_id=NEW.notification_intent_id AND w.eligible_at_utc=NEW.eligible_at_utc
) OR EXISTS (SELECT 1 FROM notification_renderings WHERE attempt_id=NEW.attempt_id)
BEGIN SELECT RAISE(ABORT,'invalid lifecycle rendering attempt binding'); END;
CREATE TRIGGER notification_renderings_no_lifecycle BEFORE INSERT ON notification_renderings
WHEN EXISTS (SELECT 1 FROM work_instances WHERE work_instance_id=NEW.work_instance_id AND work_origin_policy_id IS NOT NULL)
BEGIN SELECT RAISE(ABORT,'lifecycle slot requires a title-only rendering'); END;
CREATE TRIGGER task_completion_rendering_immutable_update BEFORE UPDATE ON task_completion_renderings
BEGIN SELECT RAISE(ABORT,'immutable lifecycle rendering'); END;
CREATE TRIGGER task_completion_rendering_immutable_delete BEFORE DELETE ON task_completion_renderings
BEGIN SELECT RAISE(ABORT,'immutable lifecycle rendering'); END;
