CREATE INDEX calendar_bare_relation_endpoints_idx
ON coordination_item_relations (source_item_id, target_item_id, relation_id, relation_type)
WHERE relation_status = 'active' AND (metadata_json IS NULL OR metadata_json = '{}');
