# Gimp.Procedure.create_config

        Source: https://developer.gimp.org/api/3.0/libgimp/method.Procedure.create_config.html

        Gimp.Procedure.create_config

### Method

# GimpProcedurecreate_config

since: 3.0

#### Declaration[src]

```

```
GimpProcedureConfig*
gimp_procedure_create_config (
 GimpProcedure* procedure
)

```

```

#### Description[src]

Create aGimpConfigwith properties that matchprocedure‘s arguments, to be used ingimp_procedure_run_config()method.

Available since: 3.0

#### Return value

Type:GimpProcedureConfig

The newGimpConfig.

The caller of the method takes ownership of the data, and is responsible for freeing it.
