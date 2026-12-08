# Buscas de leitura no ES de producao (pelo tunel) da skill ccp-cadastrar-habilidade. Nada e gravado.
# -Etapa termo: procura o termo (contido, sem diferenca de maiusculas) em todo indice vis_skill* (habilidades, sinonimos,
#   dicionario, sugestoes pendentes, aprovadas e rejeitadas, ajustes de hierarquia) e mostra os registros achados.
# -Etapa pais: para cada palavra de -Palavras, lista as habilidades do vis_skill que a contem, com os pais gravados
#   (o parent do vis_skill e achatado: pai direto e ancestrais).
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File buscar-em-producao.ps1 -Etapa termo -Termo "SAP ARIBA"
#      powershell -NoProfile -ExecutionPolicy Bypass -File buscar-em-producao.ps1 -Etapa pais -Palavras "ARIBA,ERP,PROCUREMENT"
param([Parameter(Mandatory = $true)][ValidateSet('termo', 'pais')][string]$Etapa, [string]$Termo = '', [string]$Palavras = '')
$ErrorActionPreference = 'Stop'
if ($Etapa -eq 'termo' -and -not $Termo) { throw 'informe -Termo' }
if ($Etapa -eq 'pais' -and -not $Palavras) { throw 'informe -Palavras' }
$tunnel = 'C:\eclipse-workspaces\ccp\documentation\deploy\com-tunel-de-producao.ps1'

# escapa os caracteres reservados do query_string (o espaco tambem, para o termo valer como um todo)
function ConvertTo-QueryStringLiteral([string]$text) {
	return [regex]::Replace($text.ToUpper(), '([+\-=&|><!(){}\[\]^"~*?:\\/ ])', '\$1')
}

$block = {
	$headers = @{ Authorization = $env:ES_DESTINO_AUTH }
	if ($Etapa -eq 'termo') {
		$indices = Invoke-RestMethod -Uri 'http://127.0.0.1:9210/_cat/indices/vis_skill*?h=index&format=json' -Headers $headers
		$literal = ConvertTo-QueryStringLiteral $Termo
		$body = @{ size = 20; query = @{ query_string = @{ query = "*$literal*"; lenient = $true; analyze_wildcard = $true; case_insensitive = $true } } } | ConvertTo-Json -Depth 10 -Compress
		$total = 0
		foreach ($index in ($indices | Sort-Object index)) {
			try {
				$found = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:9210/$($index.index)/_search" -ContentType 'application/json' -Headers $headers -Body $body
			} catch {
				$plain = @{ size = 20; query = @{ query_string = @{ query = "*$literal*"; lenient = $true; analyze_wildcard = $true } } } | ConvertTo-Json -Depth 10 -Compress
				$found = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:9210/$($index.index)/_search" -ContentType 'application/json' -Headers $headers -Body $plain
			}
			$count = $found.hits.total.value
			$total += $count
			"$($index.index) -> $count"
			$found.hits.hits | ForEach-Object {
				$source = $_._source
				$source.PSObject.Properties.Remove('initialsGroup')
				"   " + ($source | ConvertTo-Json -Compress -Depth 5)
			}
		}
		"TOTAL $total"
		return
	}
	foreach ($word in ($Palavras -split ',' | ForEach-Object { $_.Trim().ToUpper() } | Where-Object { $_ })) {
		$body = @{ size = 30; _source = @('skill', 'parent'); query = @{ wildcard = @{ skill = @{ value = "*$word*"; case_insensitive = $true } } } } | ConvertTo-Json -Depth 10 -Compress
		$found = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:9210/vis_skill/_search' -ContentType 'application/json' -Headers $headers -Body $body
		"== $word -> $($found.hits.total.value)"
		$found.hits.hits | ForEach-Object { "   " + $_._source.skill + "  | pais: " + (@($_._source.parent) -join ', ') }
	}
}
& $tunnel -Bloco $block
