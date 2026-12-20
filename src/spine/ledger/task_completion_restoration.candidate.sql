-- Proposed successor to schema 25. Never modify a cancelled row to restore delivery.
DROP INDEX work_instances_lifecycle_origin_unique;

CREATE UNIQUE INDEX work_instances_lifecycle_origin_unique
ON work_instances(notification_opportunity_id, delivery_target_id, work_origin_policy_id)
WHERE work_origin_policy_id IS NOT NULL AND source_work_instance_id IS NULL;

CREATE UNIQUE INDEX work_instances_lifecycle_successor_unique
ON work_instances(source_work_instance_id)
WHERE work_origin_policy_id IS NOT NULL AND source_work_instance_id IS NOT NULL;

CREATE TRIGGER lifecycle_restoration_insert BEFORE INSERT ON work_instances
WHEN NEW.work_origin_policy_id IS NOT NULL AND NEW.source_work_instance_id IS NOT NULL
AND (NEW.generation_source_kind IS NOT 'work_instance' OR NEW.generation_source_ref IS NOT NULL
     OR NEW.status IS NOT 'eligible' OR NEW.attempt_count IS NOT 0 OR NOT EXISTS (
    SELECT 1 FROM work_instances p
    WHERE p.work_instance_id=NEW.source_work_instance_id
      AND p.item_id=NEW.item_id AND p.notification_intent_id=NEW.notification_intent_id
      AND p.eligible_at_utc=NEW.eligible_at_utc AND p.delivery_target_id=NEW.delivery_target_id
      AND p.notification_opportunity_id=NEW.notification_opportunity_id
      AND p.work_origin_policy_id=NEW.work_origin_policy_id
      AND p.status='cancelled' AND p.reason_code='notification_routing_changed'
      AND p.attempt_count=0
))
BEGIN SELECT RAISE(ABORT,'invalid lifecycle restoration source'); END;

CREATE TRIGGER lifecycle_restoration_identity BEFORE UPDATE OF
work_instance_id,item_id,notification_intent_id,notification_policy_id,eligible_at_utc,
notification_opportunity_id,delivery_target_id,work_origin_policy_id,source_work_instance_id,
generation_source_kind,generation_source_ref ON work_instances
WHEN OLD.work_origin_policy_id IS NOT NULL OR NEW.work_origin_policy_id IS NOT NULL
BEGIN SELECT RAISE(ABORT,'immutable lifecycle work identity'); END;

CREATE TRIGGER lifecycle_cancelled_history BEFORE UPDATE ON work_instances
WHEN OLD.work_origin_policy_id IS NOT NULL AND OLD.status='cancelled'
BEGIN SELECT RAISE(ABORT,'immutable cancelled lifecycle work'); END;
