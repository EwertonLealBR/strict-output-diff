# strict-output-diff

[English](README.md) · Python 3.10 ou superior · Sem dependências em execução

Antes de mudar a saída estruturada de um modelo, verifique se o sistema em produção ainda consegue ler todas as respostas possíveis. O programa cria um exemplo aceito pelo esquema novo e rejeitado pelo leitor antigo.

## Teste local

```sh
python strict_output_diff.py examples/reader.json examples/writer.json --show-witness
```

```text
outside-enum at "/orders/0/status"
{"orders": [{"status": "queued"}]}
```

Nesse exemplo, o leitor só aceita pedidos com estado `sent` ou `failed`. O modelo agora pode devolver `queued`. Atualize os leitores antes de liberar essa nova opção.

```sh
python strict_output_diff.py examples/reader.json examples/narrow.json --json
```

Aqui o modelo só pode devolver `sent`, um valor aceito pelo leitor. A ordem importa. O primeiro caminho identifica o esquema de quem recebe, o segundo identifica o de quem produz. Para testar a volta à versão anterior, inverta os caminhos.

## Registros compartilhados

```sh
python strict_output_diff.py examples/reader.json examples/writer.json --json --redact
# {"compatible": false, "code": "outside-enum"}
```

O comando retorna 1. A opção `--redact` omite nomes de campos e valores de exemplo do relatório. Combinar `--redact` com `--show-witness` gera erro. Escreva as opções por inteiro. A opção não oculta comandos que o terminal registra por conta própria.

## Integração

Use `from strict_output_diff import compare` e passe os dois dicionários a `compare(leitor, produtor)`. A função retorna `None` quando há compatibilidade no recorte aceito, ou a primeira diferença com código, caminho e exemplo. Contratos fora do recorte geram `Unsupported`. Rode `python -m unittest` para verificar.

A CLI retorna 0 para compatibilidade, 1 para incompatibilidade demonstrada e 2 para erro de entrada ou recurso sem suporte. O caminho inclui nomes de campos. `--show-witness` também pode revelar valores literais. O processamento é local.

## Limites

Use o esquema JSON bruto, com raiz do tipo objeto, todos os campos obrigatórios e `additionalProperties` igual a `false` em todos os objetos. São aceitos tipos simples, listas homogêneas, objetos aninhados, `enum` e `const` escalares tipados, tipos anuláveis e referências locais sem ciclos em `$defs`. A ordem das propriedades é ignorada. Há limites de profundidade, expansão e quantidade de valores descritos no [guia técnico](README.md#supported-contracts).

Campos opcionais, expressões regulares, restrições numéricas, uniões gerais e referências externas ficam fora do escopo. A verificação avalia compatibilidade estrutural de leitores estritos. A aceitação pelo provedor, as regras de negócio e a veracidade dos dados exigem validação separada.

[Como contribuir](CONTRIBUTING.md) · [MIT](LICENSE)
