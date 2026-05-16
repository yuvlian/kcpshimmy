starting from 4.2 prod, SR forces KCP. i dont feel like adjusting my PS so i made this instead.

compiled with zig 0.17.0, feel free to compile the lib yourself

```
python shim.py --help
usage: shim.py [-h] [--listen HOST:PORT] [--target HOST:PORT]

options:
  -h, --help          show this help message and exit
  --listen HOST:PORT  UDP listen address (default: 127.0.0.1:23301)
  --target HOST:PORT  TCP target address (default: 127.0.0.1:23301)
```
