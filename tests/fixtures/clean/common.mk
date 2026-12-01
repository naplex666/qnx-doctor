ifndef QCONFIG
QCONFIG=qconfig.mk
endif
include $(QCONFIG)

define PINFO
PINFO DESCRIPTION=QNX Doctor clean fixture server
endef
INSTALLDIR=sbin
NAME=myapp
USEFILE=$(PROJECT_ROOT)/$(NAME).use

LIBS=

include $(MKFILES_ROOT)/qtargets.mk
