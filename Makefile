VENV ?= $(HOME)/.venvs/telegram-bot
PYTHON := $(VENV)/bin/python
LAUNCH_AGENT := $(HOME)/Library/LaunchAgents/com.greatbody.telegram-bridge.api.plist
PLIST := com.greatbody.telegram-bridge.api.plist

.PHONY: venv api service-install service-start service-stop service-restart service-status

venv:
	python3 -m venv "$(VENV)"

api:
	"$(PYTHON)" api.py

service-install:
	mkdir -p "$(HOME)/Library/LaunchAgents"
	cp "$(PLIST)" "$(LAUNCH_AGENT)"

service-start: service-install
	launchctl bootstrap "gui/$$(id -u)" "$(LAUNCH_AGENT)" || launchctl kickstart -k "gui/$$(id -u)/com.greatbody.telegram-bridge.api"

service-stop:
	launchctl bootout "gui/$$(id -u)" "$(LAUNCH_AGENT)"

service-restart:
	-$(MAKE) service-stop
	$(MAKE) service-start

service-status:
	launchctl print "gui/$$(id -u)/com.greatbody.telegram-bridge.api"
