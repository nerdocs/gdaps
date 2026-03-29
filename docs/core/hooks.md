# Hooks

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

## Defining hooks

On loading, GDAPS automatically discovers all hooks by calling `PluginManager.find_hooks()`. It finds all files named `gdaps_hooks.py` of your INSTALLED_APPS, and imports them. A good practice is to create all your hooks there.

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


## Implementing hooks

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

## Calling Hooks

In your application, call the hook at the appropriate place:

```python 
from gdaps.hooks import get_hooks  

for greeter_hook in get_hooks("my_app.greeter"):     
    greeter_hook("Tom", 25) 
```

## Hook Weight

You can control the order in which hooks are executed using the `weight` parameter:

```python
@hooks.implements("my_app.greeter", weight=-10)
def early_hook(name: str, age: int) -> bool:
    """Runs first"""
    pass

@hooks.implements("my_app.greeter", weight=10)
def late_hook(name: str, age: int) -> bool:
    """Runs last"""
    pass
```

Lower weight values execute first.

## Temporary Hooks (for testing)

For testing purposes, you can register hooks temporarily:

```python
from gdaps.hooks import register_temporarily

@register_temporarily("my_app.greeter")
def test_hook():
    # Hook is active during this function
    pass

# Or as context manager
with register_temporarily("my_app.greeter", my_function):
    # Hook is active here
    pass
```
