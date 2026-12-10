#[cfg(unix)]
type ClassRawStdout = std::fs::File;
#[cfg(not(unix))]
type ClassRawStdout = std::io::Stdout;

struct ClassOutput {
    text: String,
    binary: ClassBinaryOutput,
}

struct ClassBinaryOutput {
    raw: ClassRawStdout,
    pending: Vec<u8>,
    capacity: usize,
}

impl ClassBinaryOutput {
    fn write(&mut self, mut bytes: &[u8]) -> Result<(),String> {
        use std::io::Write;
        if bytes.len() > self.capacity - self.pending.len() {
            self.flush()?;
        }
        while bytes.len() > self.capacity {
            match self.raw.write(bytes) {
                Ok(0) => return Err("OSError: write returned zero bytes".to_owned()),
                Ok(written) => bytes = &bytes[written..],
                Err(error) if error.kind() == std::io::ErrorKind::Interrupted => continue,
                Err(error) => return Err(format!("OSError: {error}")),
            }
        }
        self.pending.try_reserve(bytes.len()).map_err(|_|"MemoryError".to_owned())?;
        self.pending.extend_from_slice(bytes);
        Ok(())
    }

    fn flush(&mut self) -> Result<(),String> {
        use std::io::Write;
        let mut written = 0;
        while written < self.pending.len() {
            match self.raw.write(&self.pending[written..]) {
                Ok(0) => return Err("OSError: write returned zero bytes".to_owned()),
                Ok(count) => written += count,
                Err(error) if error.kind() == std::io::ErrorKind::Interrupted => continue,
                Err(error) => {
                    self.pending.drain(..written);
                    return Err(format!("OSError: {error}"));
                }
            }
        }
        self.pending.clear();
        self.raw.flush().map_err(|error|format!("OSError: {error}"))
    }
}

impl ClassOutput {
    fn new() -> Self {
        #[cfg(unix)]
        let (raw, capacity) = {
            use std::os::fd::AsFd;
            use std::os::unix::fs::MetadataExt;
            let raw = std::fs::File::from(std::io::stdout().as_fd().try_clone_to_owned()
                .expect("cannot retain standard output"));
            let capacity = raw.metadata().map_or(131_072, |meta| meta.blksize().clamp(131_072, 8_388_608) as usize);
            (raw, capacity)
        };
        #[cfg(not(unix))]
        let (raw, capacity) = (std::io::stdout(), 131_072);
        Self {text: String::new(), binary: ClassBinaryOutput{raw, pending:Vec::new(), capacity}}
    }

    fn is_empty(&self) -> bool {
        self.text.is_empty() && self.binary.pending.is_empty()
    }

    fn write_binary(&mut self, bytes: &[u8]) -> Result<usize,String> {
        self.binary.write(bytes)?;
        Ok(bytes.len())
    }

    fn drain_text(&mut self) -> Result<(),String> {
        self.binary.write(self.text.as_bytes())?;
        self.text.clear();
        Ok(())
    }

    fn write_text(&mut self, value: &str) -> Result<(),String> {
        const CHUNK_SIZE:usize = 8192;
        if value.len() >= CHUNK_SIZE {
            self.drain_text()?;
            self.write_binary(value.as_bytes())?;
        } else {
            self.text.push_str(value);
            if self.text.len() >= CHUNK_SIZE {
                self.drain_text()?;
            }
        }
        Ok(())
    }

    fn flush_binary(&mut self) -> Result<(),String> {
        self.binary.flush()
    }

    fn flush(&mut self) -> Result<(),String> {
        self.drain_text()?;
        self.flush_binary()
    }
}
