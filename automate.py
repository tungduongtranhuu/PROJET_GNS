import json
import time
from jinja2 import Template
from netmiko import ConnectHandler

def load_files():
    with open('data_intent.json', 'r', encoding='utf-8') as f:
        intent = json.load(f)
    with open('cisco_template.j2', 'r', encoding='utf-8') as f:
        tpl = Template(f.read())
    return intent, tpl

def deploy():
    intent, tpl = load_files()
    as_map = {info['as_number']: [r['loopback'].split('/')[0] for r in info['routers']] 
              for _, info in intent['autonomous_systems'].items()}

    for _, as_info in intent['autonomous_systems'].items():
        for router in as_info['routers']:
            render_params = router.copy()
            render_params.update({
                "igp": as_info['IGP'],
                "as_number": as_info['as_number'],
                "ibgp_neighbors": [lb for lb in as_map[as_info['as_number']] if lb != router['loopback'].split('/')[0]],
                "ebgp_neighbors": router.get('ebgp_neighbors', {})
            })

            # Générer la configuration à partir du modèle Jinja2 en ajoutant les paramètres config de fichier json
            config_text = tpl.render(**render_params)

            device = {
                'device_type': 'cisco_ios_telnet',
                'host': '127.0.0.1',
                'port': router['console_port'],
                'global_delay_factor': 4,  # Augmenter le délai pour que le routeur traite les commandes IGP/BGP [cite: 74, 154]
                'auth_timeout': 100,       # Augmenter le temps d'attente de connexion pour les systèmes lourds
            }

            try:
                print(f"🚀 Configurer {router['hostname']} (Port {router['console_port']})...")
                with ConnectHandler(**device) as conn:
                    # 1. S'assurer d'être en mode Enable et désactiver la résolution de noms de domaine pour éviter les blocages de commandes
                    conn.enable() #conn.enable(): Tương đương với việc gõ lệnh enable trên router để có quyền cấu hình hệ thống.
                    conn.send_command("terminal length 0")
                    
                    # 2. Pousser la configuration principale (incluant RIP/OSPF et BGP Policy)
                    # cmd_verify=False permet d'ignorer la vérification des invites de commande intermédiaires qui causent des erreurs [cite: 13, 112]
                    #conn.send_config_set(): Il entre automatiquement en mode configure terminal, envoie toutes les commandes dans config_text, et quitte le mode de configuration à la fin.
                    output = conn.send_config_set(
                        config_text.splitlines(), 
                        delay_factor=4, 
                        cmd_verify=False
                    )
                    
                    # 3. Attendre 5 secondes pour que le routeur mette à jour la table de routage et les processus %BGP-5-ADJCHANGE [cite: 16, 122]
                    time.sleep(5) 
                    
                    # 4. Sauvegarder la configuration avec le mécanisme de traitement des questions de confirmation [confirm] [cite: 14, 52]
                    conn.send_command("write memory", expect_string=r"confirm|#")
                    conn.send_command("\n", expect_string=r"#")
                    
                print(f"✅ Succès: {router['hostname']}")
            except Exception as e:
                print(f"❌ Défaite: {router['hostname']}: {e}")

if __name__ == "__main__":
    deploy()