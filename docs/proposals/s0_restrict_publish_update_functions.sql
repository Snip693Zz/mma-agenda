-- =====================================================================
-- PROPOSITION S0 — NON APPLICABLE EN L'ÉTAT — NE PAS TRAITER COMME UNE MIGRATION
-- =====================================================================
-- Ce fichier est une proposition de relecture. Il n'a aucune version Supabase
-- et il n'est volontairement pas dans supabase/migrations/.
-- Aucune application en production n'est autorisée par la PR qui le contient.
--
-- Procédure prévue, après accord explicite et distinct du propriétaire :
--   0. Relever, le jour de l'application et avant elle, l'état des deux fonctions
--      (propriétaire, liste de droits, empreinte md5 du corps) pour comparaison ultérieure.
--   1. Appliquer UNIQUEMENT le bloc SQL ci-dessous (entre les repères BEGIN SQL et
--      END SQL) avec l'outil apply_migration, nom : s0_restrict_publish_update_functions.
--      Supabase attribue alors la version ; elle ne peut pas être choisie à l'avance.
--   2. Relire la version attribuée (list_migrations ou supabase_migrations.schema_migrations).
--   3. Déplacer le bloc SQL, sans autre modification, vers
--      supabase/migrations/<version>_s0_restrict_publish_update_functions.sql
--      et comparer son texte à la colonne statements de l'historique.
--
-- Portée : public.publish_ufc_update_event_v1(uuid) et public.publish_update_event_v1(uuid).
-- Corps, paramètres, type de retour et propriétaire ne sont pas modifiés.
-- Une fonction absente n'entraîne aucune action (simple notice).
-- Prérequis : rôles anon, authenticated et service_role présents (plateforme Supabase).
-- Le bloc DO est une instruction PostgreSQL unique : ses modifications de droits sont atomiques.
-- Il n'est pas établi qu'apply_migration exécute ce bloc et enregistre la migration
-- dans supabase_migrations.schema_migrations au sein d'une même transaction.
--
-- Contrôles à exécuter APRÈS une éventuelle application (non exécutés ici) :
--   select p.oid::regprocedure, p.proacl::text, pg_get_userbyid(p.proowner), md5(p.prosrc),
--          has_function_privilege('anon', p.oid, 'EXECUTE')          as anon_x,
--          has_function_privilege('authenticated', p.oid, 'EXECUTE') as auth_x,
--          has_function_privilege('service_role', p.oid, 'EXECUTE')  as svc_x
--     from pg_proc p
--    where p.oid in (to_regprocedure('public.publish_ufc_update_event_v1(uuid)'),
--                    to_regprocedure('public.publish_update_event_v1(uuid)'));
--   Attendu : anon_x et auth_x faux, svc_x vrai, aucune entrée PUBLIC dans proacl,
--   propriétaire et md5 du corps identiques au relevé d'avant application.
-- =====================================================================

-- BEGIN SQL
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
-- END SQL
