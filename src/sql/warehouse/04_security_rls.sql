/* =============================================================================
   04_security_rls.sql
   Row-level security on the Warehouse for SQL consumers: a user sees only the
   vendor(s) mapped to them in dw.security_user_vendor. Members of the
   'transport_admins' role see everything.

   IMPORTANT (performance): a Direct Lake semantic model that reads a table
   protected by SQL-endpoint RLS falls back to DirectQuery. For Power BI, apply
   the equivalent rule as a semantic-model RLS role instead (see PowerBI.md)
   and let the model connect with a fixed identity.
   STATUS: reference T-SQL, not executed.
   ============================================================================= */

IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'sec') EXEC('CREATE SCHEMA sec');
GO

CREATE OR ALTER FUNCTION sec.fn_vendor_predicate (@vendor_key INT)
RETURNS TABLE
WITH SCHEMABINDING
AS
RETURN
    SELECT 1 AS allowed
    WHERE IS_ROLEMEMBER('transport_admins') = 1
       OR EXISTS (SELECT 1 FROM dw.security_user_vendor m
                  WHERE m.vendor_key = @vendor_key
                    AND m.user_principal_name = USER_NAME());
GO

IF EXISTS (SELECT 1 FROM sys.security_policies WHERE name = 'vendor_policy')
    DROP SECURITY POLICY sec.vendor_policy;
GO
CREATE SECURITY POLICY sec.vendor_policy
    ADD FILTER PREDICATE sec.fn_vendor_predicate(vendor_key) ON dw.fact_trip
    WITH (STATE = ON);
GO

-- Column-level security example: estimated cost/profit are finance-only
-- GRANT SELECT ON dw.fact_trip TO [ops_analysts];
-- DENY  SELECT ON dw.fact_trip (estimated_cost, estimated_profit) TO [ops_analysts];
