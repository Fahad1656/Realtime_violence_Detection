import os
import re
import time
import math
from threading import Thread
import cv2
import numpy as np


'''
NOTA: para youtube:
#funciono, ver: https://stackoverflow.com/questions/70297028/i-have-a-problem-with-dislike-error-when-creating-an-pafy-new-url-perhaps-its
pip install youtube-dl==2020.12.2
pip install pafy
'''

def clean_str(s):
    # Cleans a string by replacing special characters with underscore _
    return re.sub(pattern="[|@#!¡·$€%&()=?¿^*;:,¨´><+]", repl="_", string=s)
class LoadStreams:
    # YOLOv5 streamloader
    def __init__(self, sources):

        if isinstance(sources, str):
            if os.path.isfile(sources):
                with open(sources) as f:
                    sources = [x.strip() for x in f.read().strip().splitlines() if x.strip()]
            else:
                raise FileNotFoundError(f"File not found: {sources}")

        elif isinstance(sources, list):
            validated = []
            for path in sources:
                if not isinstance(path, str):
                    raise TypeError(f"Invalid source type: {type(path)} → {path}")

                if not os.path.isfile(path):
                    raise FileNotFoundError(f"File not found: {path}")

                validated.append(path)

            sources = validated

        else:
            raise TypeError("sources must be a string or a list")

        # para cerrar los hilos
        self.flag_stop = False

        n = len(sources)
        self.n_streams = n
        self.imgs, self.fps, self.frames, self.threads = [None] * n, [0] * n, [0] * n, [None] * n
        self.sources = [clean_str(x) for x in sources]  # clean source names for later
        for i, s in enumerate(sources):  # index, source
            # Start thread to read frames from video stream
            st = f'{i + 1}/{n}: {s}... '
            if 'youtube.com/' in s or 'youtu.be/' in s:  # if source is YouTube video
                #check_requirements(('pafy', 'youtube_dl'))
                import pafy
                s = pafy.new(s).getbest(preftype="mp4").url  # YouTube URL
            s = eval(s) if s.isnumeric() else s  # i.e. s = '0' local webcam
            cap = cv2.VideoCapture(s)
            assert cap.isOpened(), f'{st}Failed to open {s}'
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = cap.get(cv2.CAP_PROP_FPS)  # warning: may return 0 or nan
            self.frames[i] = max(int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), 0) or float('inf')  # infinite stream fallback
            self.fps[i] = max((fps if math.isfinite(fps) else 0) % 100, 0) or 30  # 30 FPS fallback

            _, self.imgs[i] = cap.read()  # guarantee first frame
            self.threads[i] = Thread(target=self.update, args=([i, cap, s]), daemon=True)
            print(f"{st} Success ({self.frames[i]} frames {w}x{h} at {self.fps[i]:.2f} FPS)")
            self.threads[i].start()
        print('\n')  # newline


    def number_streams(self):
        return self.n_streams

    def update(self, i, cap, stream):
        # Read stream `i` frames in daemon thread
        n, f, read = 0, self.frames[i], 1  # frame number, frame array, inference every 'read' frame
        while cap.isOpened() and n < f:

        
            ###################
            if(self.flag_stop):
               break
            ###################

            n += 1
            # _, self.imgs[index] = cap.read()
            cap.grab()
            if n % read == 0:
                success, im = cap.retrieve()
                if success:
                    self.imgs[i] = im
                else:
                    print('WARNING: Video stream unresponsive, please check your IP camera connection.')
                    self.imgs[i] = np.zeros_like(self.imgs[i], dtype=np.uint8)
                    cap.open(stream)  # re-open stream if signal was lost
            time.sleep(1 / self.fps[i])  # wait time
        
        print('close resource')
        cap.release()

    def __iter__(self):
        self.count = -1
        return self

    def __next__(self):
        self.count += 1

        '''
        if not all(x.is_alive() for x in self.threads) or cv2.waitKey(1) == ord('q'):  # q to quit
            cv2.destroyAllWindows()
            raise StopIteration
        '''

        if not any(x.is_alive() for x in self.threads):  # q to quit
            print('stop streams')
            raise StopIteration
       
        '''
        NOTA: el mejor argumeto para no hacer time.sleep(1/fps) aqui 
        es que existen algoritmos que pueden tomar un tiempo de computo 
        tc tal que tc > time.sleep(1/tc), por lo que en este caso agregar 
        el tiempo de muestreo implica un retraso innecesaro.
        '''
        imgs = self.imgs.copy()

        return imgs

    def release(self):
        '''
        NOTA: esto es solo necesario en caso de que LoadStreams quiera cerrarse antes de terminar el proceso padre, ejemplo en caso de 
        necesitar procesar otro grupo de videos. Si solo se planea procesar un grupo de videos esta llamada es innecesaria ya que los hilos 
        funcionan en modo demonio
        '''
        '''
        IMPORTANTE: los hilos iniciados por esta clase solo moriran cuando el proceso padre finalice
        '''
        self.flag_stop = True
        for x in self.threads:
            print('stop')
            x.join()
         

    def __len__(self):
        return len(self.sources)  # 1E12 frames = 32 streams at 30 FPS for 30 years



if __name__ == "__main__":

   sources = 'streams.txt'
   streams = LoadStreams(sources)
   n_streams = streams.number_streams()
   print('processing {} streams'.format(n_streams))
   for imgs in streams:
       time.sleep(1.0/30)
       for i, img in enumerate(imgs):
           cv2.imshow("img_" + str(i), img)
       if(cv2.waitKey(1) == ord('q')):
           break
