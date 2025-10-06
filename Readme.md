Script para checklist das VMs no vCenter
```
pip install -r requirements.txt
python checklist.py
```

### Regras
- Irá recomendar o dimensionamento do CPU, com base na média dos ultimos 12 meses, de modo ao uso ser ≤ 50%, mantendo como minimo 2 CPU 
- Irá recomendar o dimensionamento da memória, com base na média dos ultimos 12 meses, de modo ao uso ser ≤ 50%, mantendo como minimo 2 GB
- Verifica se o relógio da VM está sincronizado com o relógio do host
- Verifica a versão do VM Tools
- Verifica se o formato do disco é Thin provisioning
- Verifica se a pasta da VM está na raiz do storage e com o mesmo nome da VM

Obs: a média remove os outliers (método: 2 desvios padrão)