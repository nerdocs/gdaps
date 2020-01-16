Frontend support
================


The `gdaps.frontend` package provides basic tools which then can be consumed by other plugins, like `gdaps-frontend-vue`

gdaps-frontend provides one section is needed for GDAPS:

```python

GDAPS = {
    "FRONTEND_ENGINE": "vue",
    "FRONTEND_DIR": "frontend",
    "FRONTEND_PKG_MANAGER": "",
}
```

There are some keys here to configure:

FRONTEND_DIR
    This is the directory for the frontend, relative to DJANGO_ROOT.
    Default is "frontend".
    
FRONTEND_ENGINE
    The engine which is used for setting up a frontend. 
    ATM it can only be "vue" or "pyside".
    In future, maybe other engines are supported (Angular, React, etc.). 
    PRs welcome. See the [gdaps-frontend-vue package](gdaps-frontend-vue.readthedocs.org)

FRONTEND_PKG_MANAGER
    This is the package manager used to init/install packages. 
    ATM you can use "yarn" or "npm". Default is *npm*.
