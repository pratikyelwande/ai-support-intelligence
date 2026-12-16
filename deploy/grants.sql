-- Run as the migration owner after upgrading a dedicated database on PostgreSQL 16.
-- Set the psql variable app_role to the existing, non-owner service login.
\set ON_ERROR_STOP on
BEGIN;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO :"app_role";
GRANT SELECT ON public.alembic_version, public.departments, public.users,
    public.refresh_sessions, public.routing_rules, public.tickets, public.ai_predictions,
    public.ticket_reviews, public.reply_drafts, public.ticket_messages, public.feedback,
    public.knowledge_state, public.knowledge_documents, public.knowledge_versions,
    public.knowledge_chunks TO :"app_role";
GRANT INSERT ON public.departments, public.users, public.refresh_sessions,
    public.tickets, public.ai_predictions, public.ticket_reviews, public.reply_drafts,
    public.ticket_messages, public.feedback, public.knowledge_documents,
    public.knowledge_versions, public.knowledge_chunks TO :"app_role";
GRANT UPDATE ON public.users, public.refresh_sessions, public.routing_rules,
    public.tickets, public.reply_drafts, public.knowledge_state,
    public.knowledge_documents TO :"app_role";
GRANT DELETE ON public.knowledge_chunks TO :"app_role";
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO :"app_role";
COMMIT;
