struct NativeRawStdin {
    #[cfg(unix)]
    file: std::io::Result<std::fs::File>,
    #[cfg(not(unix))]
    file: std::io::StdinLock<'static>,
}

impl NativeRawStdin {
    fn new() -> Self {
        #[cfg(unix)]
        {
            use std::os::fd::AsFd;
            Self {file:std::io::stdin().as_fd().try_clone_to_owned().map(std::fs::File::from)}
        }
        #[cfg(not(unix))]
        {Self {file:std::io::stdin().lock()}}
    }
    fn buffer_size(&self) -> usize {
        #[cfg(unix)]
        {
            use std::os::unix::fs::MetadataExt;
            return self.file.as_ref().ok().and_then(|file|file.metadata().ok())
                .map_or(131_072, |info|info.blksize().clamp(131_072,8_388_608) as usize);
        }
        #[cfg(not(unix))]
        {131_072}
    }
}

impl std::io::Read for NativeRawStdin {
    fn read(&mut self,destination:&mut [u8]) -> std::io::Result<usize> {
        #[cfg(unix)]
        {
            match self.file.as_mut() {
                Ok(file)=>file.read(destination),
                Err(error)=>Err(error.raw_os_error().map(std::io::Error::from_raw_os_error)
                    .unwrap_or_else(||std::io::Error::new(error.kind(),error.to_string()))),
            }
        }
        #[cfg(not(unix))]
        {self.file.read(destination)}
    }
}

struct NativeBufferedStdin(std::io::BufReader<NativeRawStdin>);

impl NativeBufferedStdin {
    fn new() -> Self {
        let raw=NativeRawStdin::new();
        Self(std::io::BufReader::with_capacity(raw.buffer_size(),raw))
    }
    fn read_raw(&mut self,destination:&mut [u8]) -> std::io::Result<usize> {
        use std::io::Read;
        loop {
            match self.0.get_mut().read(destination) {
                Err(error) if error.kind()==std::io::ErrorKind::Interrupted=>continue,
                result=>return result,
            }
        }
    }
    fn fill(&mut self) -> std::io::Result<()> {
        use std::io::BufRead;
        loop {
            match self.0.fill_buf() {
                Err(error) if error.kind()==std::io::ErrorKind::Interrupted=>continue,
                result=>return result.map(|_|()),
            }
        }
    }
    fn consume_into(&mut self,destination:&mut [u8]) -> usize {
        use std::io::BufRead;
        let input=self.0.buffer();
        let count=destination.len().min(input.len());
        destination[..count].copy_from_slice(&input[..count]);
        self.0.consume(count);
        count
    }
    fn read_block(&mut self,destination:&mut [u8]) -> std::io::Result<usize> {
        if destination.is_empty(){return Ok(0);}
        if self.0.buffer().is_empty(){return self.read_raw(destination);}
        Ok(self.consume_into(destination))
    }
    fn read1(&mut self,requested:isize) -> Result<Vec<u8>,StandardInputError> {
        let limit=if requested<0{self.0.capacity()}else{requested as usize};
        let buffered=self.0.buffer().len();
        let count=if buffered==0{limit}else{buffered.min(limit)};
        let mut result=Vec::new();
        result.try_reserve_exact(count).map_err(|_|StandardInputError::Memory)?;
        result.resize(count,0);
        let read=match self.read_block(&mut result) {
            Err(error) if error.kind()==std::io::ErrorKind::WouldBlock=>0,
            value=>value.map_err(StandardInputError::Io)?,
        };
        result.truncate(read);
        Ok(result)
    }
    fn peek(&mut self) -> Result<Vec<u8>,StandardInputError> {
        match self.fill() {
            Err(error) if error.kind()==std::io::ErrorKind::WouldBlock=>return Ok(Vec::new()),
            result=>result.map_err(StandardInputError::Io)?,
        }
        let source=self.0.buffer();
        let mut result=Vec::new();
        result.try_reserve_exact(source.len()).map_err(|_|StandardInputError::Memory)?;
        result.extend_from_slice(source);
        Ok(result)
    }
    fn readinto(&mut self,destination:&mut [u8]) -> Result<Option<usize>,StandardInputError> {
        let mut written=self.consume_into(destination);
        while written<destination.len() {
            let remaining=&mut destination[written..];
            let read=if remaining.len()>self.0.capacity(){self.read_raw(remaining)}
                else{self.fill().map(|()|self.consume_into(remaining))};
            match read {
                Ok(0)=>break,
                Ok(count)=>written+=count,
                Err(error) if error.kind()==std::io::ErrorKind::WouldBlock=>
                    return Ok(if written==0{None}else{Some(written)}),
                Err(error)=>return Err(StandardInputError::Io(error)),
            }
        }
        Ok(Some(written))
    }
}

impl std::io::Read for NativeBufferedStdin {
    fn read(&mut self,destination:&mut [u8]) -> std::io::Result<usize> {self.0.read(destination)}
    fn read_to_end(&mut self,destination:&mut Vec<u8>) -> std::io::Result<usize> {self.0.read_to_end(destination)}
}

impl std::io::BufRead for NativeBufferedStdin {
    fn fill_buf(&mut self) -> std::io::Result<&[u8]> {self.0.fill_buf()}
    fn consume(&mut self,count:usize) {self.0.consume(count)}
}
