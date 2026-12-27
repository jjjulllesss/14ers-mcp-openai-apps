BEGIN;

SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '30s';

ALTER TABLE public.mountains
    ADD CONSTRAINT mountains_mountain_id_key UNIQUE (mountain_id);

ALTER TABLE public.routes ADD COLUMN mountain_id integer;

UPDATE public.routes AS route
SET mountain_id = mountain.mountain_id
FROM public.mountains AS mountain
WHERE mountain.mountain_name = route.mountain_name;

ALTER TABLE public.routes
    ALTER COLUMN mountain_id SET NOT NULL,
    ADD CONSTRAINT routes_mountain_id_fkey
        FOREIGN KEY (mountain_id) REFERENCES public.mountains (mountain_id);

CREATE INDEX routes_mountain_id_idx ON public.routes (mountain_id);

-- Keep name-based imports working until they write the foreign key.
CREATE FUNCTION public.sync_route_mountain_id()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $function$
DECLARE
    matching_id integer;
BEGIN
    SELECT mountain_id INTO matching_id
    FROM public.mountains
    WHERE mountain_name = NEW.mountain_name;

    IF matching_id IS NULL THEN
        RAISE EXCEPTION 'A route must reference an existing mountain name.'
            USING ERRCODE = 'foreign_key_violation';
    END IF;

    IF NEW.mountain_id IS NOT NULL AND NEW.mountain_id <> matching_id THEN
        IF TG_OP = 'INSERT' THEN
            RAISE EXCEPTION 'The route mountain_id and mountain_name disagree.'
                USING ERRCODE = 'foreign_key_violation';
        ELSIF NEW.mountain_id IS DISTINCT FROM OLD.mountain_id
            OR NEW.mountain_name IS NOT DISTINCT FROM OLD.mountain_name THEN
            RAISE EXCEPTION 'The route mountain_id and mountain_name disagree.'
                USING ERRCODE = 'foreign_key_violation';
        END IF;
    END IF;

    NEW.mountain_id := matching_id;
    RETURN NEW;
END;
$function$;

REVOKE ALL ON FUNCTION public.sync_route_mountain_id() FROM PUBLIC;

CREATE TRIGGER routes_sync_mountain_id
    BEFORE INSERT OR UPDATE OF mountain_name, mountain_id ON public.routes
    FOR EACH ROW EXECUTE FUNCTION public.sync_route_mountain_id();

COMMIT;
