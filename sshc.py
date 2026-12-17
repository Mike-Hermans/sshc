import argparse
import re
import sys

from lib.config import Config


def port_number(value):
    try:
        port = int(value)
    except ValueError:
        raise ValueError("Invalid port: %s" % value)
    if not 1 <= port <= 65535:
        raise ValueError("Invalid port: %s" % value)
    return str(port)


def safe_value(value, name):
    if not value or any(char.isspace() or char in '#\'"\\' for char in value):
        raise ValueError("Invalid %s: %s" % (name, value))
    return value


def destination(value, legacy=False):
    user = None
    if '@' in value:
        user, value = value.rsplit('@', 1)
        safe_value(user, 'user')
    port = None
    if value.startswith('['):
        match = re.fullmatch(r'\[([^\]]+)\](?::([0-9]+))?', value)
        if not match:
            raise ValueError('Invalid destination: %s' % value)
        value, port = match.groups()
    elif legacy and value.count(':') == 1:
        value, port = value.rsplit(':', 1)
        if not port:
            raise ValueError('Invalid port: %s' % port)
    safe_value(value, 'hostname')
    return user, value, port_number(port) if port is not None else None


def identity_file(value):
    safe_value(value, 'identity file')
    return value if '/' in value or value.startswith('~') else '~/.ssh/' + value


class SSHC:
    commands = ('help', 'list', 'get', 'add', 'remove', 'sort', 'update')

    def __init__(self):
        self.command = sys.argv[1] if len(sys.argv) > 1 else 'list'
        self.args = sys.argv[2:]
        if self.command not in self.commands:
            print("Command '%s' not found" % self.command, file=sys.stderr)
            sys.exit(1)
        if self.command == 'help':
            self.c_help()
            return
        try:
            self.config = Config()
            getattr(self, 'c_' + self.command)()
        except (OSError, ValueError) as error:
            print('Error: %s' % error, file=sys.stderr)
            sys.exit(1)

    def require_host(self, host):
        if not self.config.get_host(host):
            raise ValueError("Host %s does not exist" % host)

    def min_args(self, args):
        if len(self.args) < len(args):
            raise ValueError("Need %s arguments (%s)" % (len(args), ', '.join(args)))

    def c_help(self):
        print("Commands:")
        print("help             | Prints this list")
        print("list             | Lists all hosts")
        print("get <host>       | Returns information for chosen host")
        print("remove <host>    | Removes a host")
        print("sort             | Sorts consecutive plain host entries")
        print("add <host> <user>@<hostname>[:port] [id_rsa key] | Adds a new host")
        print("add <host> ssh [-J jump] [-p port] [-i key] [-l user] <destination>")
        print("update <host> <parameter> <value> | Sets a parameter; use unset to remove it")

    def c_list(self):
        for config in self.config.read():
            line = '%-15s' % config['Host']
            if config.get('HostName') and config.get('User'):
                line += " [ %s@%s ]" % (config['User'], config['HostName'])
            if config.get('Port'):
                line += ":%s" % config['Port']
            if config.get('IdentityFile'):
                line += " (key: %s)" % config['IdentityFile']
            if config.get('ProxyJump'):
                line += " (jump: %s)" % config['ProxyJump']
            print(line)

    def c_get(self):
        self.min_args(['host'])
        self.require_host(self.args[0])
        for key, value in self.config.get_host(self.args[0]).items():
            print(key + ": " + value)

    def c_add(self):
        self.min_args(['host', 'user@server or ssh command'])
        host = safe_value(self.args[0], 'host alias')
        if any(char in host for char in '*?!'):
            raise ValueError('Host alias must not contain patterns')
        if self.config.get_host(host):
            raise ValueError("Host %s already exists" % host)

        new_host = {'Host': host}
        if self.args[1] == 'ssh':
            parser = argparse.ArgumentParser(prog='sshc add %s ssh' % host)
            parser.add_argument('-J', dest='jump')
            parser.add_argument('-p', dest='port', type=port_number)
            parser.add_argument('-i', dest='identity')
            parser.add_argument('-l', dest='user')
            parser.add_argument('destination')
            options = parser.parse_args(self.args[2:])
            user, server, destination_port = destination(options.destination)
            if destination_port:
                raise ValueError('Use -p to specify the port in an ssh command')
            if options.user is not None:
                user = safe_value(options.user, 'user')
            port = options.port
            if options.jump is not None:
                new_host['ProxyJump'] = safe_value(options.jump, 'jump host')
            if options.identity is not None:
                new_host['IdentityFile'] = safe_value(options.identity, 'identity file')
        else:
            if len(self.args) > 3:
                raise ValueError('Too many arguments for add')
            user, server, port = destination(self.args[1], legacy=True)
            if not user:
                raise ValueError('Invalid user@host')
            if len(self.args) == 3:
                new_host['IdentityFile'] = identity_file(self.args[2])

        new_host['HostName'] = server
        if user:
            new_host['User'] = safe_value(user, 'user')
        if port:
            new_host['Port'] = port
        self.config.add_host(new_host)
        self.config.save()
        print("%s has been added to the config file" % host)

    def c_remove(self):
        self.min_args(['host'])
        host = self.args[0]
        self.require_host(host)
        self.config.remove_host(host)
        self.config.save()
        print("%s removed from config file" % host)

    def c_update(self):
        self.min_args(['host', 'parameter', 'value'])
        if len(self.args) != 3:
            raise ValueError('Too many arguments for update')
        host, requested, value = self.args
        self.require_host(host)
        parameters = ('Host', 'HostName', 'User', 'IdentityFile', 'Port', 'ProxyJump')
        parameter = next((name for name in parameters if name.lower() == requested.lower()), None)
        if parameter is None:
            raise ValueError("Parameter '%s' is not valid; valid parameters are: %s" %
                             (requested, ', '.join(parameters)))
        if value == 'unset':
            if parameter == 'Host':
                raise ValueError('Cannot unset Host; use remove instead')
            value = False
        else:
            safe_value(value, parameter)
            if parameter == 'Port':
                value = port_number(value)
            elif parameter == 'IdentityFile':
                value = identity_file(value)
            elif parameter == 'Host':
                if any(char in value for char in '*?!'):
                    raise ValueError('Host alias must not contain patterns')
                if value.lower() != host.lower() and self.config.get_host(value):
                    raise ValueError("Host %s already exists" % value)
        self.config.update_host(host, parameter, value)
        self.config.save()
        if value is False:
            print('%s: %s has been removed' % (host, parameter))
        else:
            print('%s: %s has been set to %s' % (host, parameter, value))

    def c_sort(self):
        self.config.sort_config()
        self.config.save()
        print("Config file sorted!")
