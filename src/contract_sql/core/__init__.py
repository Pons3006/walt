"""The core has four parts and knows no extensions:

    plan_language   the building blocks every extension lowers to
    pass_runner     runs the steps, ordered from what each needs and provides
    checker         the type and grain checker
    diagnostics     every problem as a code, the place on the form and a suggested fix

form_schema.py validates form fields against the schemas in extension manifests.
"""

# The version of the plug-in contract. A manifest states the version it was written for,
# and the registry refuses any other. Installed plug-in packages state it as a dependency
# range on contract-sql instead, so the installer enforces it.
PLUGIN_API = 1
