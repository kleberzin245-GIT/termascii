# termascii — atalhos de desenvolvimento
PYTHON ?= python3
PREFIX ?= $(HOME)/.local
BIN := $(PREFIX)/bin/termascii

.PHONY: ajuda run test compilar instalar desinstalar

ajuda:
	@echo "Alvos disponíveis:"
	@echo "  make run          Abre o termascii"
	@echo "  make test         Roda a suíte de testes"
	@echo "  make compilar     Verifica a sintaxe do script e dos testes"
	@echo "  make instalar     Cria o link simbólico em $(BIN)"
	@echo "  make desinstalar  Remove o link simbólico"

run:
	./termascii.py

test:
	$(PYTHON) -m unittest discover -s tests -v

compilar:
	$(PYTHON) -m py_compile termascii.py tests/test_termascii.py

instalar:
	mkdir -p "$(dir $(BIN))"
	ln -sf "$(CURDIR)/termascii.py" "$(BIN)"
	@echo "Instalado: $(BIN) -> $(CURDIR)/termascii.py"

desinstalar:
	rm -f "$(BIN)"
	@echo "Removido: $(BIN)"
