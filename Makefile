archive := build/bash_5.2.21.orig.tar.xz
url := https://archive.ubuntu.com/ubuntu/pool/main/b/bash/bash_5.2.21.orig.tar.xz
sha256 := ec21ab4efd6bd7a6e2802fbda622b81bfc43a8095d721234d4bf075797683014
mode ?= release
tree := build/$(mode)/bash-5.2.21
flags_release := -O2 -g
flags_debug := -Og -g3 -fno-omit-frame-pointer
binary := $(tree)/bash

.PHONY: all debug test valgrind
all: $(binary)

debug:
	$(MAKE) mode=debug all

$(archive):
	mkdir -p build
	curl --fail --location --retry 2 -o $@.tmp $(url)
	mv $@.tmp $@

$(tree)/.configured: $(archive) readline.patch Makefile
	echo "$(sha256)  $(archive)" | sha256sum -c -
	mkdir -p $(dir $(tree))
	tar -xJmf $(archive) -C $(dir $(tree))
	cd $(tree) && patch -p1 < $(abspath readline.patch)
	cd $(tree) && ./configure --without-bash-malloc CFLAGS='-std=gnu11 $(flags_$(mode))'
	touch $@

$(tree)/lib/readline/smart_tab.c: smart_tab.c $(tree)/.configured
	cp $< $@

$(binary): $(tree)/lib/readline/smart_tab.c
	$(MAKE) -C $(tree)/lib/readline libreadline.a
	$(MAKE) -C $(tree) bash

test: all
	python3 tests/interactive.py $(binary) -v

valgrind: all
	mkdir -p build/valgrind
	VALGRIND=$(abspath build/valgrind) python3 tests/interactive.py $(binary) -v
