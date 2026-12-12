# Third-party notices

## PyUSB

The EDL utilities use [PyUSB](https://github.com/pyusb/pyusb), installed from
PyPI in tests as `pyusb==1.3.1`. PyUSB is not vendored. It is distributed under
the [three-clause BSD license](https://github.com/pyusb/pyusb/blob/master/LICENSE);
its copyright belongs to Wander Lairson Costa and the PyUSB contributors:

```text
Copyright 2009–2017 Wander Lairson Costa
Copyright 2009–2021 PyUSB contributors

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors
   may be used to endorse or promote products derived from this software
   without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
POSSIBILITY OF SUCH DAMAGE.
```

The EDL protocol implementation in this repository is independently written.
It references the separate GPL-3.0-licensed `bkerler/edl` project for protocol
research; that source code is not copied or bundled here.

The Firehose programmer hosted separately on Proton Drive is a third-party
`LICENSE_RESTRICTED` binary, not covered by this repository's MIT license.
