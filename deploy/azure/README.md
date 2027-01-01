# Azure deployment

One Ubuntu VM running the same Docker Compose stack, with Caddy in front (HTTPS + login).
Public ports: 80 and 443. SSH (22) is open only to the address that deploys.

```powershell
$g = "oran-demo"; $loc = "<region>"; $dns = "<unique-name>"
$ip = (Invoke-RestMethod https://api.ipify.org)
az group create -n $g -l $loc
az vm create -g $g -n oran-vm --image Ubuntu2404 --size Standard_B2ms --os-disk-size-gb 64 `
  --admin-username oran --generate-ssh-keys --public-ip-address-dns-name $dns --nsg-rule NONE
az network nsg rule create -g $g --nsg-name oran-vmNSG -n ssh --priority 1000 --destination-port-ranges 22 --source-address-prefixes $ip --protocol Tcp
az network nsg rule create -g $g --nsg-name oran-vmNSG -n web --priority 1010 --destination-port-ranges 80 443 --protocol Tcp
```

Copy the code and the dataset. `.env` is not copied: the VM creates its own secrets.

```powershell
$h = "$dns.$loc.cloudapp.azure.com"
git archive -o code.tar HEAD
scp code.tar Dataset_Clean_ML.csv Lower_Layer_Data.db "oran@${h}:"
ssh "oran@$h" "mkdir -p app && tar xf code.tar -C app && mv Dataset_Clean_ML.csv Lower_Layer_Data.db app/ && bash app/deploy/azure/setup-vm.sh $h"
```

The site address, site login, app account and service key are in `~/oran-access.txt` on the VM.

The VM is billed while it is allocated, and its disk and public IP are billed until deleted:

```powershell
az vm deallocate -g oran-demo -n oran-vm   # stop compute charges, keep everything
az vm start -g oran-demo -n oran-vm
az group delete -n oran-demo               # delete everything permanently
```
