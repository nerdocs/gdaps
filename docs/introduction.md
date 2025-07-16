---
title: Introduction
---

# Introduction to GDAPS
 

This library allows Django to make real "pluggable" apps.

A standard Django "app" is *reusable* (if done correctly), but is not *pluggable*,
like being distributed and "plugged" into a Django main application without modifications. GDAPS is filling this gap.

The reason you want to use GDAPS is: **you want to create an application that should be extended via plugins**. GDAPS consists of a few bells and twistles where Django lacks "automagic":

GDAPS apps...

* are automatically found using setuptools' entry points
* can provide their own URLs which are included and merged into urlpatterns automatically
* can define `Interfaces`, and [hooks](hooks.md] that other GDAPS apps then can implement
* can provide Javascript frontends that are found and compiled automatically (WorkInProgress)


## GDAPS working "modes"


The ["observer pattern"](https://en.wikipedia.org/wiki/Observer_pattern) plugin system is completely decoupled from the PluginManager
(which manages GDAPS pluggable Django apps), so basically you have two choices to use GDAPS:

### Simple mode

Use `Interfaces`, and `Implementations`  **without a complete plugin/module system**. It's not necessary to divide your application into GDAPS apps or create separate packages to use GDAPS.
Just code your application as a monolithic django application and have an
easy-to-use "observer pattern" plugin system.

* import gdaps
* Define an `gdaps.api.Interface` anywhere
* Create one or more implementations of it and
* iterate over the interface to get all the implementations, no matter where they are in the code.

Just *importing* the python files with your implementations will make them work automatically.

Use this if you just want to structure your Django software using an "observer pattern".
This is used within GDAPS itself.


### Full mode

Use GDAPS as a **full-featured framework to create modular applications**.

* Add "gdaps" to your INSTALLED_APPS.
* Create a plugin using `cookiecutter gl:nerdocs/gdaps-plugin-cookiecutter` (or `./manage.py startplugin`, which basically a wrapper), and install them via pip, (or add them to your INSTALLED_APPS).

You have a `gdaps.PluginManager` available then, and after a `manage.py migrate`
and `manage.py syncplugins`,
Django will have all GDAPS plugins recognized as models too, so you can easily
administer them in your Django admin.

This "full" usage enables you to create fully-fledged extensible applications enabling
third party plugins that can be distributed via PyPi.

See [usage](usage.md) for further instructions.

### Simple Hooks
GDAPS also provides the [Hooks](usage.md#hooks) sub-framework, which lets you define very simple "hooks" functions that can be implemented in plugins - without to subclass any interface - just functions. You can use them in any of the modes.
