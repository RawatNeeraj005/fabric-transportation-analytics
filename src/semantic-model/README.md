# Semantic model (TMDL)

Hand-authored TMDL for a Direct Lake semantic model over the Warehouse `dw` schema. Not deployed from this
repository; validate by opening in Tabular Editor 2/3 or committing into a Fabric Git-integrated workspace
(add a `definition.pbism` file there).

```
definition/
|-- model.tmdl                    model settings + table/role references
|-- expressions.tmdl              DatabaseQuery (Sql.Database placeholder endpoint)
|-- relationships.tmdl            11 many-to-one relationships (dropoff zone inactive)
|-- tables/                       one file per table; measures live on Trips.tmdl
`-- roles/Vendor Scope.tmdl       dynamic RLS
```

Replace `<workspace-sql-endpoint>` and `<wh_transport-guid>` in `expressions.tmdl` before deploying.
