# Registra (ou refaz) no Agendador de Tarefas do Windows a tarefa "JobsNow - vagas do mes aos candidatos": todo dia 1 de
# cada mes as 00:00, enviar-vagas-do-mes-aos-candidatos.ps1 no modo enviar, com a saida em
# c:\logs\vagas-do-mes\execucao-<AAAAMM>.log. Roda com o usuario logado (precisa da variavel application_properties, do
# gcloud autenticado e de C:\segredos); se a maquina estiver desligada a meia-noite, roda assim que ligar
# (StartWhenAvailable). Nao e um Cloud Run Job porque o legado profissionais2 so existe no Elasticsearch 7.4 desta maquina.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File agendar-vagas-do-mes-aos-candidatos.ps1 [-Remover]
param([switch]$Remover)
$ErrorActionPreference = 'Stop'
$taskName = 'JobsNow - vagas do mes aos candidatos'
$script = Join-Path $PSScriptRoot 'enviar-vagas-do-mes-aos-candidatos.ps1'

$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($existing) { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false }
if ($Remover) { "tarefa removida: $taskName"; exit 0 }

# o Register-ScheduledTask nao tem gatilho mensal: o XML da tarefa diz dia 1 de todos os meses
$command = "& '$script' -Modo enviar *> ('c:\logs\vagas-do-mes\execucao-' + (Get-Date -Format 'yyyyMM') + '.log')"
$encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($command))
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$start = (Get-Date -Day 1).AddMonths(1).Date.ToString('yyyy-MM-ddT00:00:00')
$xml = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>E-mail mensal das vagas dos ultimos 7 dias aos candidatos (curriculos de producao e legado profissionais2).</Description></RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>$start</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByMonth>
        <DaysOfMonth><Day>1</Day></DaysOfMonth>
        <Months><January/><February/><March/><April/><May/><June/><July/><August/><September/><October/><November/><December/></Months>
      </ScheduleByMonth>
    </CalendarTrigger>
  </Triggers>
  <Principals><Principal id="Author"><UserId>$user</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <WakeToRun>true</WakeToRun>
    <ExecutionTimeLimit>PT6H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>powershell.exe</Command>
      <Arguments>-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -EncodedCommand $encoded</Arguments>
      <WorkingDirectory>$PSScriptRoot</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"@
Register-ScheduledTask -TaskName $taskName -Xml $xml | Out-Null
Get-ScheduledTask -TaskName $taskName | Get-ScheduledTaskInfo | Select-Object TaskName, NextRunTime | Format-List
