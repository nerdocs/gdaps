# Template Plugins

Plugins usually provide not only interfaces for the backend, but also for the frontend. GDAPS supports plugin rendering in Django templates, which have to follow a certain pattern. Define your interface in the providing app, e.g. as usually in `.api.interfaces`, and let it inherit `gdaps.api.interfaces.ITemplatePlugin`. Don't forget to document your interface, so that the implementor knows what to expect.

```python
# main_app/api/interfaces.py

from gdaps.api import Interface
from gdaps.api.interfaces import ITemplatePlugin


class AnyItem(ITemplatePlugin):
    """Any list item, must contain a <li> element as root."""
```

This defines the plugin interface your plugins can implement. You have to follow a certain pattern here, or let your interface inherit from `ITemplatePlugin`, which helps your IDE with auto-suggestions. The mixin defines a few methods and attributes you can make use of:

## ITemplatePlugin

This mixin provides a few predefined attributes that eases your work.

`template`
:   A string that is directly rendered as Template. For simple & small templates, e.g. one-liners. 
    If this attribute is present, it is used preferrably.


`template_name`
:   The usual django-like template name, where to find the template file within the `templates` directory, 
    like `my_app/any_item.html` This attribute is used, if no `template` attribute is provided.


`context`
:   a dict that provides the context for template rendering. It updates the global context.


If you want to customize it further, see `gdaps.api.interfaces.ITemplatePlugin`.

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

## The `render_plugins` tag  

Now in your main app's template, render the plugins using the `render_plugins` tag, with the interface name as parameter:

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

## Using Template Files

For more complex templates, use `template_name` instead of `template`:

```python
# in plugin A
from main_app.api.interfaces import AnyItem

class SayFooItem(AnyItem):
    template_name = "myplugin/foo_item.html"
```

Create the template file at `myplugin/templates/myplugin/foo_item.html`.

## Adding Context

You can provide additional context for your template:

```python
from main_app.api.interfaces import AnyItem

class MyPluginItem(AnyItem):
    template = "<li>{{ message }}</li>"
    
    @property
    def context(self):
        return {"message": "Hello from plugin!"}
```

Or as a static attribute:

```python
class MyPluginItem(AnyItem):
    template = "<li>{{ message }}</li>"
    context = {"message": "Hello from plugin!"}
```
