ALTER FUNCTION public.publish_ufc_create_event_v1(uuid) SECURITY DEFINER;
REVOKE ALL ON FUNCTION public.publish_ufc_create_event_v1(uuid) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.publish_ufc_create_event_v1(uuid) TO service_role;
DO $test$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM public.ufc_publication_policy WHERE policy_key='create_event_v1' AND enabled=false) THEN RAISE EXCEPTION 'Politique non desactivee'; END IF;
 IF has_function_privilege('anon','public.publish_ufc_create_event_v1(uuid)','EXECUTE') OR has_function_privilege('authenticated','public.publish_ufc_create_event_v1(uuid)','EXECUTE') THEN RAISE EXCEPTION 'Acces public interdit'; END IF;
END $test$;
SET LOCAL ROLE service_role;
DO $test$ BEGIN
 IF public.publish_ufc_create_event_v1(gen_random_uuid())->>'status' IS DISTINCT FROM 'disabled' THEN RAISE EXCEPTION 'Echec du test service_role'; END IF;
END $test$;
RESET ROLE;