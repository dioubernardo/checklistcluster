import sys

try:
    from pyVim.connect import SmartConnect, Disconnect
    from pyVmomi import vim
    from colorama import Fore, Style, init
except ImportError as e:
    print("Erro: biblioteca não encontrada:", e.name)
    print("Por favor, instale as dependências com:")
    print("   pip install pyvmomi colorama")
    sys.exit(1)

import ssl
import getpass
import statistics
import datetime

init(autoreset=True)

vc_host = input("IP vCenter: ").strip()
vc_user = input("Usuário: ").strip()
senha = getpass.getpass("Senha: ")

# Ignora certificado (se for autoassinado)
context = ssl._create_unverified_context()

# Conectar no vCenter
si = SmartConnect(
    host=vc_host,
    user=vc_user,
    pwd=senha,
    sslContext=context
)

content = si.RetrieveContent()

# Pega todas as VMs
container = content.viewManager.CreateContainerView(
    content.rootFolder, [vim.VirtualMachine], True
)

# Dicionário de tipos de VMware Tools e suas últimas versões conhecidas
tools_versions = {
    "guestToolsTypeOpenVMTools": {
        "descricao": "Open VM Tools",
        "versao": "12421" # peguei do template do ubuntu 24.04
    },
    "guestToolsTypeTar": {
        "descricao": "VMware Tools",
        "versao": "10346"
    }
}

def get_metric_average(perf_manager, vm, counter_id, days=365):
    """Obtém a média da métrica (removendo outliers) para a VM."""
    end_time = datetime.datetime.now()
    start_time = end_time - datetime.timedelta(days=days)

    metric_id = vim.PerformanceManager.MetricId(counterId=counter_id, instance="")
    query = vim.PerformanceManager.QuerySpec(
        entity=vm,
        metricId=[metric_id],
        startTime=start_time,
        endTime=end_time,
        intervalId=300  # 5 minutos
    )
    stats = perf_manager.QueryPerf(querySpec=[query])
    if not stats or not stats[0].value or not stats[0].value[0].value:
        return None
    
    values = stats[0].value[0].value
    values = [v / 100 for v in values]
    
    # Remove outliers (método: 2 desvios padrão)
    if len(values) > 2:
        mean = statistics.mean(values)
        stdev = statistics.stdev(values)
        filtered = [v for v in values if abs(v - mean) <= 2 * stdev]
        if filtered:
            return round(statistics.mean(filtered), 2)
    return round(statistics.mean(values), 2)

perf_manager = content.perfManager

content = si.RetrieveContent()
for counter in perf_manager.perfCounter:
    if counter.groupInfo.key == 'cpu' and counter.nameInfo.key == 'usage' and counter.rollupType == 'average':
        cpu_counter_id = counter.key
    if counter.groupInfo.key == 'mem' and counter.nameInfo.key == 'usage' and counter.rollupType == 'average':
        mem_counter_id = counter.key

for vm in container.view:
    summary = vm.summary
    template_flag = " (Template)" if summary.config.template else ""
    
    # Estado da VM
    power_state = summary.runtime.powerState
    if power_state == "poweredOn":
        power_label = Fore.GREEN + "ON"
    else:
        power_label = Fore.RED + "OFF"
    print(f"\nVM: {summary.config.name}{template_flag} [{power_label + Style.RESET_ALL}]")

    print(f"  CPUs: {summary.config.numCpu}")

    if (not summary.config.template) and (power_state == "poweredOn"):
        # Consumo médio do último ano
        cpu_avg = get_metric_average(perf_manager, vm, cpu_counter_id)
        if cpu_avg is None:
            cpu_str = f"{Fore.RED}N/A"
        elif cpu_avg < 30:
            cpu_str = f"{Fore.BLUE}{cpu_avg}%"
        elif cpu_avg < 70:
            cpu_str = f"{Fore.GREEN}{cpu_avg}%"
        else:
            cpu_str = f"{Fore.RED}{cpu_avg}%"
        suggested_cpus = max(2, round(summary.config.numCpu * cpu_avg / 50))
        if suggested_cpus != summary.config.numCpu:
            suggested_cpus = f"{Fore.YELLOW}{suggested_cpus}"
        else:
            suggested_cpus = f"{Fore.GREEN}{suggested_cpus}"

        print(f"    Média uso último ano: {cpu_str}")
        print(f"    Sugestão CPUs para uso ≤ 50%: {suggested_cpus}")

    mem = summary.config.memorySizeMB/1024
    print(f"  Memória: {mem:.0f} GB")

    if (not summary.config.template) and (power_state == "poweredOn"):
        mem_avg = get_metric_average(perf_manager, vm, mem_counter_id)
        mem_str = f"{mem_avg}%" if mem_avg is not None else "N/A"
        if mem_avg is None:
            mem_str = f"{Fore.RED}N/A"
        elif mem_avg < 30:
            mem_str = f"{Fore.BLUE}{mem_avg}%"
        elif mem_avg < 70:
            mem_str = f"{Fore.GREEN}{mem_avg}%"
        else:
            mem_str = f"{Fore.RED}{mem_avg}%"
        if mem_avg is not None:
            suggested_mem = max(2, round(mem * mem_avg / 50))
        else:
            suggested_mem = "N/A"
        if suggested_mem != mem:
            suggested_mem = f"{Fore.YELLOW}{suggested_mem} GB"
        else:
            suggested_mem = f"{Fore.GREEN}{suggested_mem} GB"
        
        print(f"    Média uso último ano: {mem_str}")
        print(f"    Sugestão memória para uso ≤ 50%: {suggested_mem}")

    # Sincronização do relógio
    sync_time = Fore.GREEN + "Sim" if vm.config.tools.syncTimeWithHost else Fore.RED + "Não"
    print(f"  Sincroniza relógio com host: {sync_time + Style.RESET_ALL}")

    # VMware Tools aprimorado
    tool_type = vm.config.tools.toolsInstallType
    tool_version = str(vm.config.tools.toolsVersion)
    if tool_type in tools_versions:
        desc = tools_versions[tool_type]["descricao"]
        ultima_versao = tools_versions[tool_type]["versao"]
        if tool_version == ultima_versao:
            cor = Fore.GREEN
        else:
            cor = Fore.YELLOW
        print(f"  VM Tools: {desc} ({cor}{tool_version}{Style.RESET_ALL})")
    else:
        print(f"  VM Tools: {Fore.RED}Tipo desconhecido ({tool_type}) - Versão: {tool_version}{Style.RESET_ALL}")

    # Discos da VM
    for dev in vm.config.hardware.device:
        if isinstance(dev, vim.vm.device.VirtualDisk):
            # Descobre tipo do disco
            if dev.backing.thinProvisioned:
                disk_type = Fore.GREEN + "Thin"
            elif getattr(dev.backing, "eagerlyScrub", False):
                disk_type = Fore.RED + "Thick Eager Zeroed"
            else:
                disk_type = Fore.RED + "Thick Lazy Zeroed"
            print(f"  Disco: {dev.deviceInfo.label} - {dev.capacityInKB/1024/1024:.2f} GB ({disk_type + Style.RESET_ALL})")
            
            # fileName: '[datastore] VMNAME/VMNAME.vmdk'
            file_name = dev.backing.fileName
            volume = file_name.split(']')[0][1:].strip()
            path = file_name.split(']')[1].strip()
            base_folder = path.split('/')[0] if '/' in path else ""

            if base_folder != summary.config.name:
                path_color = Fore.RED
            else:
                path_color = Style.RESET_ALL

            print(f"    Volume: {volume}")
            print(f"    Path: {path_color}{path}{Style.RESET_ALL}")

    # Ocupação no datastore
    usage = summary.storage
    if usage:
        print(f"  Storage Usage: {usage.committed/1024/1024/1024:.2f} GB")

container.Destroy()
Disconnect(si)
