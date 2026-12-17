import os
import re
import shlex


DIRECTIVE = re.compile(r'^\s*([^\s=#]+)\s*(?:=\s*|\s+)(.*?)\s*$')
PARAMETERS = {
    name.lower(): name
    for name in ('Host', 'HostName', 'User', 'IdentityFile', 'Port', 'ProxyJump')
}


def directive(line):
    match = DIRECTIVE.match(line)
    if not match:
        return None, None
    return match.group(1).lower(), match.group(2)


class Config:
    path = os.path.expanduser('~/.ssh/')

    def __init__(self):
        with open(os.path.join(self.path, 'config'), encoding='utf-8') as config:
            lines = config.readlines()

        self.preamble = []
        self.blocks = []
        current = self.preamble
        for line in lines:
            key, value = directive(line)
            if key in ('host', 'match'):
                current = []
                self.blocks.append(current)
            current.append(line)

    def _host_names(self, block):
        key, value = directive(block[0])
        if key != 'host':
            return []
        return shlex.split(value, comments=True)

    def _find_host(self, host):
        for block in self.blocks:
            if host.lower() in (name.lower() for name in self._host_names(block)):
                return block
        return None

    def _values(self, block):
        values = {}
        for line in block:
            key, value = directive(line)
            if key:
                name = PARAMETERS.get(key, key)
                if name not in values:
                    values[name] = value
        return values

    def read(self):
        return [self._values(block) for block in self.blocks if self._host_names(block)]

    def get_host(self, host):
        block = self._find_host(host)
        return self._values(block) if block else None

    def add_host(self, host):
        if self.blocks:
            last = self.blocks[-1]
        else:
            last = self.preamble
        if last and not last[-1].endswith('\n'):
            last[-1] += '\n'
        if last and last[-1].strip():
            last.append('\n')
        self.blocks.append(['%s %s\n' % item for item in host.items()] + ['\n'])

    def remove_host(self, host):
        block = self._find_host(host)
        if len(self._host_names(block)) != 1:
            raise ValueError('Cannot remove a shared Host entry; edit it manually')
        index = self.blocks.index(block)
        previous = self.blocks[index - 1] if index else self.preamble
        previous.extend(line for line in block[1:]
                        if not line.strip() or line.lstrip().startswith('#'))
        self.blocks.remove(block)

    def update_host(self, host, parameter, value):
        block = self._find_host(host)
        if len(self._host_names(block)) != 1:
            raise ValueError('Cannot update a shared Host entry; edit it manually')
        indices = [i for i, line in enumerate(block)
                   if directive(line)[0] == parameter.lower()]
        if value is False:
            if not indices:
                raise ValueError("Parameter '%s' is not set for host %s" % (parameter, host))
            for index in reversed(indices):
                del block[index]
        elif indices:
            block[indices[0]] = '%s %s\n' % (parameter, value)
        else:
            if not block[-1].endswith('\n'):
                block[-1] += '\n'
            block.append('%s %s\n' % (parameter, value))

    def sort_config(self):
        # Pattern and Match blocks are boundaries: moving them can change precedence.
        def sortable(block):
            names = self._host_names(block)
            return len(names) == 1 and not any(c in names[0] for c in '*?!')

        start = 0
        while start < len(self.blocks):
            if not sortable(self.blocks[start]):
                start += 1
                continue
            end = start
            while end < len(self.blocks) and sortable(self.blocks[end]):
                end += 1
            names = [self._host_names(block)[0].lower() for block in self.blocks[start:end]]
            if len(names) != len(set(names)):
                raise ValueError('Cannot sort duplicate Host entries without changing precedence')
            self.blocks[start:end] = sorted(
                self.blocks[start:end], key=lambda block: self._host_names(block)[0].lower()
            )
            start = end

    def save(self):
        with open(os.path.join(self.path, 'config'), 'w', encoding='utf-8') as config:
            config.writelines(self.preamble)
            if self.preamble and self.blocks and not self.preamble[-1].endswith('\n'):
                config.write('\n')
            for index, block in enumerate(self.blocks):
                config.writelines(block)
                if index + 1 < len(self.blocks) and not block[-1].endswith('\n'):
                    config.write('\n')
