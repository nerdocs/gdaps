# Plugin Security

GDAPS provides several mechanisms to control which plugins are allowed to load.

## Namespace enforcement

By default, GDAPS only loads plugins whose **distribution package name** matches the top-level namespace of the entry point group.

The rule is derived automatically: the first segment of the group name becomes the required prefix.

| Entry point group | Accepted package names |
|-------------------|----------------------|
| `myapp.plugins`   | `myapp-*` / `myapp_*` |
| `acme.extensions` | `acme-*` / `acme_*`  |

A package named `rogue-package` that registers itself into `myapp.plugins` will be skipped with a warning and never loaded.

This is enabled by default. To opt out (not recommended):

```python
# settings.py
GDAPS = {
    "ENFORCE_PLUGIN_NAMESPACE": False,
}
```

## Allow-list of distributions

`alter_installed_apps(..., allowed_dists=[...])` limits discovery to the named distributions — in that call and in
every later lookup GDAPS makes (middleware, context processors, `gdaps.plugins`, the dependency graph). The default,
`None`, puts no limit on it. Names are compared PEP 503-normalised, so `my_plugin`, `my-plugin` and `My.Plugin` name
the same distribution.

```python
# settings.py
PluginManager.alter_installed_apps(INSTALLED_APPS, "myapp.plugins", allowed_dists=["myapp", "myapp-wiki"])
```

It is a parameter rather than a `GDAPS` setting because `alter_installed_apps` runs while the settings module is
still being imported — a test settings module that star-imports the real one cannot hand `settings.GDAPS` over yet.

A host uses it to boot with a subset of what is installed — a test run that should see only one plugin and what that
plugin declares, without building a venv of its own. It narrows; it does not protect: a distribution left out is not
loaded through GDAPS, but its code can still be imported by anything that names it.

## Plugin signing

For environments where you need cryptographic proof that a plugin has not been tampered with, GDAPS supports Ed25519 signature verification.

### Setup

Generate a key pair with the management command:

```bash
uv run manage.py createpluginkeys
```

Add the **public key** to your Django settings:

```python
GDAPS = {
    "PLUGIN_SIGNING_PUBKEY": "ssh-ed25519 AAAA...",
    "REQUIRE_SIGNED_PLUGINS": True,
}
```

For key rotation, use the list form instead:

```python
GDAPS = {
    "PLUGIN_SIGNING_PUBKEYS": [
        "ssh-ed25519 AAAA...",  # new key
        "ssh-ed25519 BBBB...",  # old key, keep until all plugins are re-signed
    ],
    "REQUIRE_SIGNED_PLUGINS": True,
}
```

### Signing a plugin

Run this in the plugin's source directory before publishing:

```bash
uv run manage.py signplugin --private-key path/to/private.key
```

This creates a `MANIFEST.SIG` file that is included in the distribution package.

### Behavior

| Situation | `REQUIRE_SIGNED_PLUGINS = False` | `REQUIRE_SIGNED_PLUGINS = True` |
|-----------|----------------------------------|----------------------------------|
| No signature file | loaded normally | rejected, startup aborts |
| Valid signature | loaded normally | loaded normally |
| Invalid / tampered signature | skipped, error logged | rejected, startup aborts |

!!! warning
    `REQUIRE_SIGNED_PLUGINS = False` (the default) means unsigned plugins load without verification.
    Set it to `True` in production deployments where you control the signing pipeline.

## Recommendation

Use **both** mechanisms together for the strongest supply-chain protection:

1. `ENFORCE_PLUGIN_NAMESPACE = True` (default) — rejects packages outside your namespace
2. `REQUIRE_SIGNED_PLUGINS = True` — rejects packages whose contents have been tampered with
3. A committed `uv.lock` with hash pinning — prevents unexpected packages from being installed at all
