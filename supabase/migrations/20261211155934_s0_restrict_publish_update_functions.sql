-- S0 : retirer EXECUTE à PUBLIC, anon et authenticated sur deux fonctions de publication
-- et l'accorder explicitement à service_role. Fonction absente : notice, aucune action.
DO $s0$
DECLARE
  v_sig text;
BEGIN
  FOREACH v_sig IN ARRAY ARRAY[
    'public.publish_ufc_update_event_v1(uuid)',
    'public.publish_update_event_v1(uuid)'
  ] LOOP
    IF to_regprocedure(v_sig) IS NULL THEN
      RAISE NOTICE 'S0 : fonction absente, aucune action : %', v_sig;
    ELSE
      EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC, anon, authenticated', v_sig);
      EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO service_role', v_sig);
      RAISE NOTICE 'S0 : droits d''execution restreints : %', v_sig;
    END IF;
  END LOOP;
END
$s0$;
