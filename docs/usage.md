---
title: Usage
---

# GDAPS Usage

If you use git in your project, install the `gitpython` module (`pip install gitpython`). `startplugin` 
will determine your git user/email automatically and use it.

Create a plugin using a Django management command:

```bash
./manage.py startplugin fooplugin
```

This command asks a few questions, creates a basic Django app in the plugin path chosen in 
`PluginManager.find_plugins()`. 

You now have two choices for this plugin:

* add it statically to `INSTALLED_APPS`: see [Static plugins](#static-plugins).
* make use of the dynamic loading feature: see [Dynamic plugins](#dynamic-plugins).

## Static plugins

In most of the cases, you will ship your application with a few "standard" plugins that are statically installed. 
These plugins must be loaded *after* the `gdaps` app.

```python 
# ...

INSTALLED_APPS = [
    # ... standard Django apps and GDAPS
    "gdaps",

    # put "static" plugins here too:
    "myproject.plugins.fooplugin",
]
```

This plugin app is loaded as usual, but your GDAPS enhanced Django application can make use of it's GDAPS features.

## Dynamic plugins

By installing a plugin with pip, you can make your application aware of that plugin too:

```bash
pip install -e myproject/plugins/fooplugin
```

This installs the plugin as python module into the site-packages and makes it discoverable using setuptools. From this moment on it should be already registered and loaded after a Django server restart.

Of course this also works when plugins are installed from PyPi or from other directories, they don't have to be in the project's `plugins`folder. You can conveniently start developing plugins in there, and later move them into their own repository.

## The plugin AppConfig

Plugins' AppConfigs must provide an inner class named `PluginMeta`, or a so named attribute pointing to an external class. For more information see `gdaps.api.PluginMeta`{.interpreted-text
role="class"}.

## Interfaces

Plugins can define interfaces, which can then be implemented by other plugins. The cookiecutter template contains an`<app_name>/api/interfaces.py` file automatically. It's not obligatory to put all Interface definitions in `api.interfaces`, but it is a recommended coding style for GDAPS plugins:

```python
from gdaps import Interface

class ITextRenderer(Interface):
    """Documentation of the interface"""

    __instantiate_plugins__ = True  # is the default
    text_type = None

    def render(self):
        pass
```

Predefined attributes are:

`__instantiate_plugins__`

If ``__instantiate_plugins__ = True`` is set (which is the default), implementations are **instantiated when registered**. Iterating over the interface directly returns **instances** of the plugin.


```python
for plugin in ITextRenderer:
    compiled_text = plugin.render()
```

If you use `__instantiate_plugins__ = False`, the plugins are not instantiated at registration, and iterations over 
instances will return **classes**, not instances. This may be desired for reducing memory footprint, for data classes, 
or plugin classes that just contain static or class methods.

```python

class INonInstanceInterface(Interface):
    __instantiate_plugins__ = False
    name:str ="Default name"
    
    @classmethod
    def some_classmethod(cls):
        pass

class MyPlugin(INonInstanceInterface):
    
    @classmethod
    def some_classmethod(cls):
        print(cls)

for plugin in INonInstanceInterface:
    print(plugin.name)  # class attribute: INonInstanceInterface.name
    plugin.some_classmethod()
    # if you need instances, you have to instantiate the plugin here.
    # this is not recommended.
    p = plugin()
    p.do_something()
```

Interfaces can not be inherited to create other interfaces. If you subclass an interface, you will create an 
[Implementation](#Implementations) instead.

If you want to create some similar interfaces, use Mixins:

```python
class IQuackWalkMixin:
    def do_something(self):
        pass

    def walk(self):
        pass

 class IDuck(IQuackWalkMixin):
    name = "Duck"

class IGoose(IQuackWalkMixin):
    name = "Goose"
```

This way you can create interfaces that inherit from one or more mixins.

### Abstract Interfaces

Sometimes you want to create a base class for multiple interfaces that shares common logic or attributes, but shouldn't be registered as a standalone interface itself. You can achieve this by setting the `__abstract__ = True` attribute in the class definition.

```python
from gdaps.api import Interface

class IBaseInterface(Interface):
    __abstract__ = True
    
    def common_method(self):
        # some shared logic
        pass

class IReal(IBaseInterface):
    # This will be registered as a real interface
    pass

class AnotherReal(IBaseInterface):
    # This will also be registered
    pass
```

Abstract interfaces:
* Are **not registered** in the interface registry.
* Cannot be iterated over (since they aren't registered).
* Serve purely as base classes for other interfaces.

Note that `__abstract__` is **not inherited**. Subclasses of an abstract interface are considered real interfaces unless they also explicitly set `__abstract__ = True`.

## Implementations

You can then easily implement an interface in any other file (in the same plugin or in another plugin) by subclassing 
the interface. Let's imagine a simple interface for letting plugins modify persons after creating them in a view:

```python
class IModifyPersonAfterCreate(Interface)
    """Modify persons after creating them in a view"""
    def modify(self, person: Person):
        """modify the person"""
```

You can straight-forwardly use implementations that are bound to an interface by iterating over that interface, 
anywhere in your code - here in the CreateView of the main app:

```python
from django.views.generic import CreateView
from myproject.plugins.fooplugin.api.interfaces import IModifyPersonAfterCreate

class CreatePersonView(CreateView):
    ...

    def form_valid(self, form):
        for plugin in IModifyPersonAfterCreate:
            plugin.modify(form.instance)
```

After defining an interface, any plugin found by GDAPS can implement this interface, let's say we want to capitalize 
the first name of the person:

```python
from myproject.plugins.fooplugin.api.interfaces import IModifyPersonAfterCreate

class PersonFirstnameCapitalizer(IModifyPersonAfterCreate):
    weight = 10

    def modify(self, person):
        person.first_name = person.first_name.capitalize()
```

Liek saie above, depending on the `__instantiate_plugins__` Meta flag, iterating over an Interface returns either a **class** (`__instantiate_plugins__ = False`) or an **instance**(`__instantiate_plugins__ = True`), which is the default.

## Plugin Forms

A common pattern in extensible applications is a form that **collects input fields from multiple plugins** — for example a registration or settings page where every installed plugin can contribute its own fields.  GDAPS provides `PluginForm` and `PluginFormMixin` for exactly this purpose.

### How it works

1. You define a **form extension point** — a concrete interface that inherits from `IFormFieldProvider`.
2. Your form subclasses `PluginForm` and sets `interface` to that extension point.
3. Plugins implement the concrete interface and contribute fields, validation logic, and save behaviour.

Everything else — wiring up fields, calling validation hooks, delegating to plugin save methods — is handled automatically by `PluginForm`.

### 1. Define the extension point

Put the extension-point interface in your app's `api/interfaces.py`:

```python
# myapp/api/interfaces.py
from gdaps.api.interfaces import IFormFieldProvider

class IRegistrationFormFields(IFormFieldProvider):
    """Extension point for the user registration form."""
```

### 2. Create the form

```python
# myapp/forms.py
from django import forms
from gdaps.forms import PluginForm
from myapp.api.interfaces import IRegistrationFormFields

class RegistrationForm(PluginForm):
    interface = IRegistrationFormFields

    # Your own fields come first …
    username = forms.CharField(max_length=150)
    password = forms.CharField(widget=forms.PasswordInput)

    def save(self):
        user = User.objects.create_user(
            username=self.cleaned_data["username"],
            password=self.cleaned_data["password"],
        )
        # Delegate saving to all plugins
        self.save_plugins()
        return user
```

### 3. Implement the interface in a plugin

```python
# myplugin/forms.py
from django import forms
from myapp.api.interfaces import IRegistrationFormFields

class NewsletterFields(IRegistrationFormFields):
    # Lower weight → fields appear earlier in the form (default: 0)
    weight = 10

    def get_fields(self):
        return {
            "subscribe_newsletter": forms.BooleanField(
                required=False,
                label="Subscribe to our newsletter",
            )
        }

    def clean(self, form):
        # Optional: cross-field validation.
        # Use form.add_error() to attach errors to specific fields.
        pass

    def save(self, form):
        if form.cleaned_data.get("subscribe_newsletter"):
            # … persist the preference
            pass
```

### Plugin interface reference

`IFormFieldProvider` defines three optional methods that plugin implementations can override:

`get_fields() → dict`
:   Return a `{field_name: Field}` mapping.  Fields are added to the host form in
    ascending `weight` order.  All fields from the same plugin appear consecutively,
    providing natural visual grouping.  Return an empty dict (the default) to
    contribute no fields.

`clean(form) → None`
:   Called automatically during the form's `clean()` cycle, after Django's own
    field-level validation.  Use `form.add_error(field_name, message)` to attach
    validation errors so they are rendered next to the relevant field.

`save(form) → None`
:   Called by `PluginForm.save()` (or `save_plugins()` for `ModelForm`).
    Access submitted values through `form.cleaned_data`.

`weight`
:   An integer that controls the order in which this plugin's fields appear
    relative to other plugins.  Lower values appear first (default: `0`).

`title`
:   A string that provides a human-readable label for this plugin's section
    in the rendered form.  Used by the `fields_by_plugin` property and
    template helpers to render section headers.  Defaults to `""`.

### Using with ModelForm

For `ModelForm`-based host forms, use `PluginFormMixin` instead of `PluginForm`
and call `save_plugins()` manually after the instance has been saved:

```python
from django import forms
from gdaps.forms import PluginFormMixin
from myapp.api.interfaces import IProfileFormFields

class ProfileForm(PluginFormMixin, forms.ModelForm):
    interface = IProfileFormFields

    class Meta:
        model = UserProfile
        fields = ["bio", "avatar"]

    def save(self, commit=True):
        instance = super().save(commit=commit)
        self.save_plugins()   # let plugins persist their own fields
        return instance
```

!!! note
    `PluginFormMixin` is a plain Python mixin.  It works with any `forms.Form` or
    `forms.ModelForm` subclass — just put it **before** the form base class in the
    MRO so its `__init__` and `clean()` run first.

### Field ordering and grouping

Fields contributed by plugins are appended to the form's field list in `weight`
order.  Your form's own fields always come first, followed by plugin fields in
ascending `weight` order.  All fields from a single plugin are always consecutive,
giving each plugin a natural "group" within the rendered form.

To influence where your plugin's fields appear relative to others, set a lower
(earlier) or higher (later) `weight`:

```python
class EarlyPlugin(IMyFormFields):
    weight = -10   # appears before plugins with weight 0

class LatePlugin(IMyFormFields):
    weight = 50    # appears after plugins with weight 0
```

### Rendering grouped fields in templates

When you render a form with `{{ form }}`, all fields are rendered in a flat list
with no visual separation between plugins. For better UX, you may want to render
section headers or wrap each plugin's fields in a `<fieldset>`.

Each plugin field carries two attributes you can use in templates:

- `field._plugin` — the plugin instance (or `None` for host form fields)
- `field._plugin_title` — the plugin's `title` attribute (defaults to `""`)

#### Option 1: Using `{% ifchanged %}`

```django
{% for field in form %}
    {% ifchanged field._plugin %}
        {% if field._plugin %}<h3>{{ field._plugin_title }}</h3>{% endif %}
    {% endifchanged %}
    {{ field }}
{% endfor %}
```

#### Option 2: Using `fields_by_plugin`

The `fields_by_plugin` property returns a list of `(plugin, fields)` tuples,
grouped by plugin with host form fields first:

```django
{% for plugin, fields in form.fields_by_plugin %}
    {% if plugin %}
        <fieldset>
            <legend>{{ plugin.title }}</legend>
    {% else %}
        <fieldset>
            <legend>Your Details</legend>
    {% endif %}
    {% for field in fields %}{{ field }}{% endfor %}
    </fieldset>
{% endfor %}
```

The first tuple has `None` as the plugin for fields defined directly on the form
class. Subsequent tuples contain the plugin instance and its contributed fields.

#### Setting a section title

Each plugin can define a `title` attribute to display a human-readable section header:

```python
class ProfileAvatarFields(IProfileFormFields):
    weight = 10
    title = "Profile Picture"

    def get_fields(self):
        return {"avatar": forms.ImageField(required=False)}
```

If no `title` is set, the section header will be empty (useful when you only need
the grouping without titles).

---

## Hooks

Sometimes a complete plugin structure with interfaces, plugin classes and full implementations are overwhelming and shoot over the target. In simpler cases, you just need "hooks" at specific points in your application where plugins can "hook into".

This is solved by GDAPS' **hooks** sub-framework. Hooks are designed to be flexible and easy to use. 

!!! note
    Credits: The code is basically copied (and improved) from the Wagtail 7 hooks framework.

While hooks seem to be similar to Django's [signal/slot mechanism](https://docs.djangoproject.com/en/5.2/topics/signals/), there are a few differences:

| Django Signals/Slots                                                                                        | GDAPS hooks                                             |
|-------------------------------------------------------------------------------------------------------------|---------------------------------------------------------|
| Signals are just "emitted", so they don't expect any value to be returned. Communication goes only one-way. | Hooks can call a function that returns a value.         |
| Slot functions are not enforced to match arguments/return values.                                           | GDAPS Hooks' arguments must  match the hook definitions |
| Loose coupling of signals/slots                                                                             | Plugin functions can be directly called                 |


You can use both in your app/plugins, GDAPS hooks **and** Django signals/slots. 

### Defining hooks

On loading, GDAPS automatically discovers all hooks by calling [PluginManager.find_hooks()]{.title-ref}. It finds all files named [gdaps_hooks.py]{.title-ref} of your INSTALLED_APPS, and imports them. A good practice is to create all your hooks there.

Any app can *define* hooks using the `@define` decorator. You can do that in any file that is imported at django start, but it is recommended to put your hook definitions in your app's public `api.py` file.

```python
# your_app/api.py
from gdaps import hooks  

hooks.define("my_app.greeter", (int, str), bool) 
```

This defines a hook named "my_app.hook_name", that takes an `int` and a `str` as arguments, and is expected to return a boolean.

The second argument is the signature of the function, as tuple of types. GDAPS enforces the correct signatures at declaration time, so your code can't run when you don't use type annotations in your plugins. This is considered good programming practice, and having the wrong types at plugin extension arguments could lead to serious bugs, so we reduce errors by enforcing type annotations.

GDAPS does not enforce hook naming (yet?), but it is strongly recommended to use the convention `<app-name>.<hook-name>` for the name. Namespacing always helps to keep things separated.

You can define that hook everywhere in your code, but we recommend to do it in your applications' `api.py`.


### Implementing hooks

In a plugin, register your hook implementations with the `@hooks.implements` decorator.
The name of the function itself does not matter, but it must use the exact types of arguments and the return type that was defined before.

```python 
from gdaps import hooks


@hooks.implements("my_app.greeter")
def hello(name: str, age: int) -> bool:
    print(f"Hello {name}, you are probably {age} years old.")
    return True


@hooks.implements("my_app.greeter")
def goodbye(name: str, age: int) -> bool:
    print(f"Goodbye {name}, I don't care about your age.")
    return True


@hooks.implements("my_app.greeter")
def unfriendly_greeter(name: str, age: int) -> bool:
    print("Booh. Greeters are nonsense.")
    return False
```

In your application, call the hook at the appropriate place:

```python 
from gdaps.hooks import get_hooks  

for greeter_hook in get_hooks("my_app.greeter"):     
    greeter_hook("Tom", 25) 
```


## Template support

Plugins usually provide not only interfaces for the backend, but also
for the frontend. GDAPS supports plugin rendering in Django templates,
which have to follow a certain pattern. Define your interface in the
providing app, e.g. as usually in `.api.interfaces`, and let it inherit
`gdaps.api.interfaces.ITemplatePlugin`{.interpreted-text
role="class"}. Don't forget to document your interface, so that the
implementor knows what to expect.

```python
# main_app/api/interfaces.py

from gdaps.api import Interface
from gdaps.api.interfaces import ITemplatePlugin


class AnyItem(ITemplatePlugin):
    """Any list item, must contain a <li> element as root."""
```

This defines the plugin interface your plugins can implement. You have to
follow a certain pattern here, or let your interface inherit from
`ITemplatePlugin`, which helps your IDE with auto-suggestions. The
mixin defines a few methods and attributes you can make use of:

## ITemplatePlugin

This mixin provides a few predefined attributes that eases your work.

template

:   A string that is directly rendered as Template. For simple & small templates, e.g. one-liners. 
    If this attribute is present, it is used preferrably.


template_name

:   The usual django-like template name, where to find the template file within the `templates` directory, 
    like `my_app/any_item.html` This attribute is used, if no `template` attribute is provided.


context

:   a dict that provides the context for template rendering. It updates the global context.


If you want to customize it further, see [`gdaps.api.interfaces.ITemplatePlugin`]().

Now, in your other plugins, create the implementation:

```python
# in plugin A

from main_app.api.interfaces import AnyItem

class SayFooItem(AnyItem):
    template = "<li>Foo!</li>"


# in plugin B

from main_app.api.interfaces import AnyItem

class SayBarItem(AnyItem):
    template = "<li>Bar!</li>"
```

### The `render_plugins` tag  

Now in your main app's template, render the plugins using the
`render_plugins` tag, with the interface name as parameter:

```django
{% load gdaps %}

<h1>Plugin sandbox</h1>
<ul>
    {% render_plugins "IAnyItem" %}
</ul>
```

That's all. GDAPS finds any plugins implementing this interface and renders them, one after another, in place. In this example, the resulting HTML code would be:

```html
<li>Foo</li><li>Bar!</li>
```

As said before, the plugin templates can contain anything you like, not only `<li>` elements. You can use it for select options, cards on a dashboard, or whole page contents - it's up to you.

## Extending Django's URL patterns

### App URLs

App URLs are automatically detected by GDAPS/Django and put into your app's namespace. First, you have to add a code fragment to your global urls.py file:

```python
from gdaps.pluginmanager import PluginManager
urlpatterns = PluginManager.urlpatterns() + [
    # add your usual, fixed, non-plugin paths here.
]
```

GDAPS then loads and imports all available plugins' *urls.py* files, collects their `urlpatterns` variables and merges them into your application's global urlpattern, using your plugin's `app_name` as namespace:

```python
from .views import MyUrlView, SomeViewSet
from django.views.generic import TemplateView
# fooplugin/urls.py

app_name = "foo"

# This will be included under the "foo/" namespace
urlpatterns = [
    path("", TemplateView("foo/index.html").as_view(), name="index"),
    path("detail/", MyUrlView.as_view(), name="detail"),

    # ...
]
```

### Global URLs

Sometimes, plugins need to provide top level URLs like `/about/` GDAPS also lets your plugin create those global, not namespaced URLs easily by using the `root_urlpatterns` attribute in your plugin's urls.py.
Url paths defined in `root_url_patterns` are always treated like they were in your global `urls.py`.

```python
app_name = "about"

# This will be merged into the global "/" urlpattern
root_urlpatterns = [
    path("about/", SomeViewSet.as_view(), name="api")
]

# and the ones under "/about/..."
urlpatterns =  [...]
```


!!! note
    Plugins are self-responsible for their URLs and namespaces, and that they don't collide with others.

### URL hooks

A third option which is a common pattern is that a plugin provides a extension point under which *other* plugins can 
create sub-URLs. This is needed when you e.g. create an API, or a dashboard, or administration sites that should 
be pluggable. This is easy too with GDAPS. In `your_app/api/interfaces`, create a plugin interface:

```python
class IDashboardURL(Interface):
    urlpatterns = []
```

This interface offers a urlpattern that is included dynamically into the dashboard.

In your global 'urls.py' file, you can include the interface as `dashboard/`:

```python
urlpatterns = [
    ...
]
for plugin in IDashboardURL:
    urlpatterns += plugin.urlpattern
```

Add an IDashBoardURL implementation to your plugin's urls.py, and its urlpatterns will show up in the dashboard automatically:

```python
# in myplugin
from your_app.api.interfaces import IDashboardURL
from . import views

class MyPluginDashboardURL(IDashboardURL):  # class name doesn't matter.
    urlpatterns = [
        path("about/", views.DashboardIndexView.as_view(), name="index/")
    ]
```


## Per-plugin Settings

GDAPS allows your application to have own settings for each plugin easily, which provide defaults, and can be overridden in the global `settings.py` file. Look at the example conf.py file (created by `./manage.py startplugin fooplugin`), and adapt to your needs:

```python
from django.test.signals import setting_changed
from gdaps.conf import PluginSettings

NAMESPACE = "FOOPLUGIN"

# Optional defaults. Leave empty if not needed.
DEFAULTS = {
    "MY_SETTING": "somevalue",
    "FOO_PATH": "django.blah.foo",
    "BAR": [
        "baz",
        "buh",
    ],
}

# Optional list of settings that are allowed to be in "string import" notation. Leave empty if not needed.
IMPORT_STRINGS = (
    "FOO_PATH"
)

# Optional list of settings that have been removed. Leave empty if not needed.
REMOVED_SETTINGS = ( "FOO_SETTING" )


fooplugin_settings = PluginSettings("FOOPLUGIN", None, DEFAULTS, IMPORT_STRINGS)
```

Detailed explanation:

DEFAULTS

:   The `DEFAULTS` are, as the name says, a default array of settings. If `fooplugin_setting.BLAH` is not set by 
    the user in settings.py, this default value is used.

IMPORT_STRINGS

:   Settings in a *dotted* notation are evaluated, they return not the string, but the object they point to. 
    If it does not exist, an `ImportError` is raised.

REMOVED_SETTINGS

:   A list of settings that are forbidden to use. If accessed, an `RuntimeError` is raised.
    This allows very flexible settings - as dependant plugins can easily import the `fooplugin_settings` 
    from your `conf.py`. However, the created conf.py file is not needed, so if you don't use custom settings at all, 
    just delete the file.

# Admin site

GDAPS provides support for the Django admin site. The built-in
`GdapsPlugin` model automatically are added to Django's admin site, and
can be administered there.

!!! note
    As GdapsPlugin database entries must not be edited directly, they are
    shown read-only in the admin. **Please use the 'syncplugins'
    management command to update the fields from the file system.** However,
    you can enable/disable or hide/show plugins via the admin interface.

If you want to disable the built-in admin site for GDAPS, or provide a
custom GDAPS ModelAdmin, you can do this using:

```python
GDAPS = {
    "ADMIN": False
}
```

## Signals

If you are using Django signals in your plugin, we recommend to put them
into a `signals` submodule. Import it then from the `AppConfig.ready()`
method.

```python
def ready(self):
    # Import signals if necessary:
    from . import signals  # NOQA
```

Don't overuse the `ready()` method. Have a look at the [Django documentation of `ready()`](https://docs.djangoproject.com/en/stable/ref/applications/#django.apps.AppConfig.ready).
