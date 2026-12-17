# SSH Config manager

A simple way to manage hosts from your ~/.ssh/config file.

Config:
```
Host *
IdentityFile ~/.ssh/id_rsa
UseKeyChain yes
AddKeysToAgent yes

Host project-sandbox
HostName vps-1.example-project.com
User devops

Host project-prod
HostName vps-2.example-project.com
User devops

Host container
HostName project-containers.com
User devops
Port 2228
```

SSHC List:
```
[user:~]$ sshc
*               (key: ~/.ssh/id_rsa)
project-sandbox [ devops@vps-1.example-project.com ]
project-prod    [ devops@vps-2.example-project.com ]
container       [ devops@project-containers.com ]:2228
```

## Commands

`sshc` (or `sshc list`) lists configured hosts. Use:

```
sshc help
sshc get <host>                         # Show a host's settings
sshc add <alias> <user>@<host>[:port] [key]
sshc add <alias> ssh [options] <destination>
sshc update <host> <parameter> <value>  # Set a setting; use "unset" to remove it
sshc remove <host>
sshc sort
```

## Adding a server

For a simple connection, give `add` the destination and optionally a key:

```
sshc add container2 devops@project-containers.com:2229 ~/.ssh/id_ed25519
```

To use SSH command options, include `ssh` after the alias and provide the
destination as you would with SSH:

```
sshc add container3 ssh -J jumphost -i ~/.ssh/id_ed25519 -p 2228 devops@project-containers.com
```

The supported options are `-J` (jump host), `-p` (port), `-i` (identity
file), and `-l` (user). These are saved as `ProxyJump`, `Port`,
`IdentityFile`, and `User` in the host entry. Other SSH options are rejected
rather than silently ignored; jump hosts are only configured when `-J` is
provided.

Use `sshc update container3 ProxyJump another-jumphost` to change the jump
host, or `sshc update container3 ProxyJump unset` to remove it. Host
parameter names are case-insensitive.

Existing comments, global settings, `Match` blocks, and repeated directives
are preserved when editing. Shared `Host` entries with multiple names must
be edited manually. Sorting only reorders consecutive single-name hosts;
pattern and `Match` blocks remain in place.

Using it:
```
[user:~]$ ssh container2
```
