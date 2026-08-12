-- Create the Apache AGE property graph. Nodes/edges are populated from the
-- relational tables by `python -m app.scripts.setup` (idempotent), so the graph
-- and the relational data never drift. We just create the empty graph here so it
-- exists on first boot.
LOAD 'age';
SET search_path = ag_catalog, "$user", public;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM ag_catalog.ag_graph WHERE name = 'customs') THEN
        PERFORM ag_catalog.create_graph('customs');
    END IF;
END
$$;
