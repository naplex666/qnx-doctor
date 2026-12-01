ifndef QCONFIG
QCONFIG=qconfig.mk
endif
include $(QCONFIG)

INSTALLDIR=sbin
NAME=myapp

LIBS=

# B1: the target include and the info block are missing on purpose.
