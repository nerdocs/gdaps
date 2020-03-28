

project_name=tmp

virtualenv -p /usr/bin/python3 .venv
. .venv/bin/activate

pip install gdaps
django-admin startproject $project_name .

sed -i "s/'django.contrib.staticfiles',/'django.contrib.staticfiles',\n    'gdaps.core',/" ${project_name}/settings.py

sed -i "s/import os/import os\nfrom gdaps.pluginmanager import PluginManager/" ${project_name}/settings.py
sed -i "s/MIDDLEWARE = \[/INSTALLED_APPS += PluginManager.find_plugins('$project_name.plugins')\n\nMIDDLEWARE = \[/" ${project_name}/settings.py

./manage.py migrate
./manage.py createsuperuser --username admin --email email@example.com
./manage.py syncplugins

echo "*** to change into the venv, use ***"
echo "    . .venv/bin/activate"
echo "start the server with"
echo "    ./manage.py runserver"
