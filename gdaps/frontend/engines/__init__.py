from pkg_resources import iter_entry_points

for entry_point in iter_entry_points(group="gdaps.plugins", name=None):
    # load all engines - they are GDAPS plugins
    engine = entry_point.load()


