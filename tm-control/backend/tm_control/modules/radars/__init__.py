"""The radars' own settings: what each radar answered and, with the routes, how its settings are kept (/api/v1/radars).

The module's Module is in router.py, not here: the router imports the Location module's config access, and the Location
router imports `reported` from this package, so importing the router here would make the packages import each other.
"""
