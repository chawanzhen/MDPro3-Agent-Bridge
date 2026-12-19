"""Full-information teaching records. No seat files or live rooms are import sources."""
import hashlib
import os
import struct
import tempfile
from pathlib import Path

from drive import read_json
from lesson_core import QUESTIONS
from session import GAME, SECOND_GAME, fixed_name, i32, write_json, write_replay

CLIENTS = {'main':GAME, 'deepseek':SECOND_GAME}
# Same query masks as MDPro3 CoreWrapper.Refresh in puzzle mode.
QUERIES = {4:0x91fff,8:0x681fff,2:0x181fff,16:0x81fff,64:0x81fff,1:0x81fff,32:0x81fff}


class LessonReplay:
    def __init__(self):
        self.messages = []
        self.last = {}

    def refresh(self, core):
        for zone, flags in QUERIES.items():
            for side in (0,1):
                size = core.lib.query_field_card(core.handle,side,zone,flags,core.buf,0)
                data = core.buf[:size]
                if self.last.get((side,zone)) != data:
                    self.messages.append(bytes([6,side,zone])+data)
                    self.last[side,zone] = data
        core.check()

    def record(self, core, msg):
        k = msg[0]
        if k==162:
            names = ('教学 A','---','教学 A','教学 B','---','教学 B')
            name_packet = bytes([235])+b''.join(fixed_name(name,50) for name in names)+i32(msg[1]+1)
            self.messages = [msg,name_packet]
            self.last.clear()
            self.refresh(core)
        elif k in QUESTIONS or k==5:
            self.refresh(core)
            if k==5:
                self.messages.append(msg)
        elif k!=1:
            self.messages.append(msg)

    def save(self, teacher, reason):
        if not self.messages or self.messages[0][0]!=162:
            raise ValueError('未收到原生残局初始场面')
        if reason=='teacher_finish':
            text = '教学演示到此结束'.encode('utf8')
            self.messages.append(struct.pack('<BH',164,len(text))+text+b'\x00')
        elif self.messages[-1][0]!=5:
            raise ValueError('没有收到原生胜负消息')
        path = teacher/'lesson.yrp3d'
        write_replay(path,self.messages)
        write_json(teacher/'replay.json',{'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                                         'messages':len(self.messages),'reason':reason})


def import_replay(run, client):
    room = read_json(run/'room.json',{})
    result = read_json(run/'result.json',{})
    if room.get('lesson') not in ('exam','demo') or room.get('phase')!='finished' or not result:
        raise ValueError('只允许导入已结束的教学局')
    teacher = run/'teacher'
    info = read_json(teacher/'replay.json',{})
    if not info:
        raise ValueError('没有教学回放，请用新版重新开局录制')
    data = (teacher/'lesson.yrp3d').read_bytes()
    if hashlib.sha256(data).hexdigest()!=info['sha256'] or info['reason']!=result['reason']:
        raise ValueError('教学回放校验失败')
    folder = CLIENTS[client]/'Replay'
    if not folder.is_dir():
        raise ValueError(f'客户端回放目录不存在 {folder}')
    status = '收题' if result['reason']=='teacher_finish' else '终局'
    base = f'教学-{run.resolve().name[:60]}-{status}'
    # Publish a complete copy without overwriting another replay or linking to the original.
    with tempfile.NamedTemporaryFile(dir=folder,suffix='.tmp',delete=False) as handle:
        tmp = Path(handle.name)
        handle.write(data)
    try:
        index = 1
        while True:
            suffix = '' if index==1 else f'-{index}'
            target = folder/f'{base}{suffix}.yrp3d'
            try:
                os.link(tmp,target)
                return target
            except FileExistsError:
                if target.is_file() and target.read_bytes()==data:
                    return target
                index += 1
    finally:
        tmp.unlink(missing_ok=True)
