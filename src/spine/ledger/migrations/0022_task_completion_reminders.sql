-- The migration driver first rebuilds the three checked tables under one lock.
CREATE UNIQUE INDEX notification_policies_lifecycle_active_unique
ON notification_policies(item_id, version)
WHERE target_anchor_role='task_lifecycle' AND status='active';

DROP INDEX work_instances_notification_opportunity_unique;
CREATE UNIQUE INDEX work_instances_notification_opportunity_unique
ON work_instances(notification_opportunity_id, delivery_target_id)
WHERE notification_opportunity_id IS NOT NULL AND work_origin_policy_id IS NULL;

CREATE UNIQUE INDEX work_instances_lifecycle_origin_unique
ON work_instances(notification_opportunity_id, delivery_target_id, work_origin_policy_id)
WHERE work_origin_policy_id IS NOT NULL;

CREATE INDEX work_instances_lifecycle_slot_idx
ON work_instances(item_id, notification_intent_id, eligible_at_utc, work_instance_id)
WHERE work_origin_policy_id IS NOT NULL;

CREATE UNIQUE INDEX work_instances_lifecycle_runnable_unique
ON work_instances(item_id, notification_intent_id, eligible_at_utc)
WHERE work_origin_policy_id IS NOT NULL AND status IN ('eligible','in_progress');

CREATE TRIGGER lifecycle_policy_target_insert BEFORE INSERT ON notification_policies
WHEN NEW.target_anchor_role='task_lifecycle'
 AND NOT EXISTS (SELECT 1 FROM coordination_items WHERE item_id=NEW.item_id AND item_type='task')
BEGIN SELECT RAISE(ABORT,'task lifecycle policy requires a task'); END;

CREATE TRIGGER lifecycle_schedule_family_insert BEFORE INSERT ON notification_schedules
WHEN (NEW.schedule_kind='repeat_while_open') != EXISTS (
    SELECT 1 FROM notification_policies WHERE policy_id=NEW.policy_id AND target_anchor_role='task_lifecycle'
)
BEGIN SELECT RAISE(ABORT,'notification schedule and target families disagree'); END;

CREATE TRIGGER lifecycle_work_origin_insert BEFORE INSERT ON work_instances
WHEN NEW.notification_policy_id IS NOT NULL
 AND EXISTS (SELECT 1 FROM notification_policies WHERE policy_id=NEW.notification_policy_id
             AND work_origin_policy_id IS NOT NEW.work_origin_policy_id)
BEGIN SELECT RAISE(ABORT,'task lifecycle work requires its policy origin'); END;

CREATE TRIGGER lifecycle_work_protected_insert BEFORE INSERT ON work_instances
WHEN NEW.work_origin_policy_id IS NOT NULL AND EXISTS (
    SELECT 1 FROM work_instances AS w
    WHERE w.work_origin_policy_id IS NOT NULL AND w.item_id=NEW.item_id
      AND w.notification_intent_id=NEW.notification_intent_id AND w.eligible_at_utc=NEW.eligible_at_utc
      AND (w.status='in_progress' OR w.attempt_count>0 OR EXISTS (
          SELECT 1 FROM side_effect_attempts a WHERE a.work_instance_id=w.work_instance_id))
)
BEGIN SELECT RAISE(ABORT,'task lifecycle slot has protected history'); END;
