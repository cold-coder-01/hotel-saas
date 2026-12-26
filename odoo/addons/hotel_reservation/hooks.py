def pre_init_hook(env):
    """The room exclusion constraint (hotel.room.occupancy) compares room ids with `=` inside a GiST
    index, which needs btree_gist. It is a trusted extension: the database owner may create it."""
    env.cr.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
