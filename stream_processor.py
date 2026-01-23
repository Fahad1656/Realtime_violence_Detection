import cv2
from threading import Thread
import queue
import time
import numpy as np
from read_streams import LoadStreams


def do_nothing_callback_t(tc):
    #simuling processing time
    def do_nothing_callback(list_clips):
        time.sleep(tc)
        print('do_nothing_callback for {} seconds'.format(tc))
        result = (True, None)
        return result
    return do_nothing_callback


class AbstractStreamProcessor():
      def __init__(self, sources, fps_sample, fps_proc, n_frames_proc, processing_callback, q_size_max = 1000, flag_debug = False):
          
          streams = LoadStreams(sources)
          self.n_streams = streams.number_streams()
          
          #self.processing_callback = processing_callback


          q_frames = queue.Queue(maxsize = q_size_max)
          q_proc = queue.Queue(maxsize = q_size_max)#esta cola podria reducirse en tamaño teniendo en cuenta fps_proc
          q_out = queue.Queue(maxsize = q_size_max)#esta cola podria reducirse en tamaño teneindo en cuenta fps_proc
          q_join = queue.Queue(maxsize = q_size_max)
          self.q_join = q_join

          '''
          NOTA: esta clase funciona solo en modo demonio
          '''
          self.flag_exit = False
          if(flag_debug):
             self.thread_read = Thread(target=self.func_read_debug, args=(streams, fps_sample, fps_proc, n_frames_proc, q_frames, q_proc), daemon=True)
          else:
             self.thread_read = Thread(target=self.func_read, args=(streams, fps_sample, fps_proc, n_frames_proc, q_frames, q_proc), daemon=True)

          self.thread_proc = Thread(target=self.func_proc, args=(self.n_streams, n_frames_proc, q_proc, q_out, processing_callback), daemon=True)
          self.thread_join = Thread(target=self.func_join, args=(fps_sample, n_frames_proc, q_out, q_frames, q_join), daemon=True)

      
      def number_streams(self):
          return self.n_streams

      def start(self):
          self.thread_read.start()
          self.thread_proc.start()
          self.thread_join.start()

      def func_read_debug(self, streams, fps_sample, fps_proc, n_frames_proc, q_frames, q_proc):

          step = float(fps_sample)/fps_proc
          idxs = [int(float(i)*step) for i in range(0, fps_proc)]
          cnt = 0
          cnt_idx = 0

          for imgs in streams:
              prev_time = time.time()

              ######sample each 1/fps_sample#######
              time.sleep(1/fps_sample)
              #####################################

        
              #Note: data send to join frames = (flag_proc, imgs)
              #Note: data send to processing = (ret, flag_proc, imgs)
              if(cnt >= fps_sample):
                 cnt = 0
              i = (cnt % fps_sample)
              if(i == idxs[cnt_idx % fps_proc]):

                 ##########flag_proc = True########
                 q_frames.put((True, imgs))
                 q_proc.put((True, True, imgs))
                 ##################################

                 cnt_idx = cnt_idx + 1
              else:
           
                 #########flag_proc = False########
                 q_frames.put((False, imgs))
                 #q_proc.put((True, False, imgs)) #uso futuro
                 ##################################

              cnt = cnt + 1 

              if(self.flag_exit):
                break

              fps = int(1/(time.time() - prev_time))
              print('fps read: ', fps, ' q_frames: ', q_frames.qsize(), ' q_proc: ', q_proc.qsize())

   
          #esto garantiza que func_proc termine la obtencion del bloque de datos
          for _ in range(0, n_frames_proc):
              #q_proc.put([False, False, None])
              q_proc.put([False, False, self.n_streams*[None]])

          print('Ending in func_read_debug')


      def func_read(self, streams, fps_sample, fps_proc, n_frames_proc, q_frames, q_proc):
    
          step = float(fps_sample)/fps_proc
          idxs = [int(float(i)*step) for i in range(0, fps_proc)]
          cnt = 0
          cnt_idx = 0


          for imgs in streams:
              #prev_time = time.time()

              ######sample each 1/fps_sample#######
              time.sleep(1/fps_sample)
              #####################################

        
              #Note: data send to join frames = (flag_proc, imgs)
              #Note: data send to processing = (ret, flag_proc, imgs)
              if(cnt >= fps_sample):
                 cnt = 0
              i = (cnt % fps_sample)
              if(i == idxs[cnt_idx % fps_proc]):

                 ##########flag_proc = True########
                 q_frames.put((True, imgs))
                 q_proc.put((True, True, imgs))
                 ##################################

                 cnt_idx = cnt_idx + 1
              else:
           
                 #########flag_proc = False########
                 q_frames.put((False, imgs))
                 #q_proc.put((True, False, imgs)) #uso futuro
                 ##################################

              cnt = cnt + 1 

              if(self.flag_exit):
                break

              #fps = int(1/(time.time() - prev_time))
              #print('fps read: ', fps, ' q_frames: ', q_frames.qsize(), ' q_proc: ', q_proc.qsize())

   
          #esto garantiza que func_proc termine la obtencion del bloque de datos
          for _ in range(0, n_frames_proc):
              #q_proc.put([False, False, None])
              q_proc.put([False, False, self.n_streams*[None]])

          print('Ending in func_read')


      def func_proc(self, n_streams, n_frames_proc, q_proc, q_out, processing_callback):
      #def func_proc(self, n_streams, n_frames_proc, q_proc, q_out):


          #Note: result = (ret, out), where out, in general, can be a object
          last_ret = True
          while(True):

               #Se inicia para evitar conflictos de memoria con el exterior
               list_clips = [n_frames_proc*[None] for _ in range(n_streams)]

               for i in range(n_frames_proc):
                    ##########getting data#############

                    ret, flag_proc, imgs = q_proc.get()
            
                    for j in range(n_streams):
                        list_clips[j][i] = imgs[j] 

                    ###################################
                    last_ret = ret


               if(not last_ret):
                  print('Stop in func_proc') 
                  q_out.put((False, None))
                  break

               #########realizar procesamiento aqui###########
               '''
               NOTA: 
               Para procesamiento en tiempo, el tiempo de computo tc debe ser 
               tal que:
                               tc <= n_frames_proc/fps_proc
               Es decir, el tiempo de computo debe ser menor o igual al tiempo
               necesario para reunir los frames a procesar. En estas condiciones
               es decir, tc <= n_frames_proc/fps_proc, el tiempo total de retraso 
               en q_join será:
                            tr = (n_frames_proc/fps_proc) + tc
               y el tamaño de q_join será:
                            q_frames.qsize() = fps_sample*tr

               Note que cuando tc = n_frames_proc/fps_proc entonces el tiempo de retraso tr
               será 2*tc, por lo que q_frames.qsize() se estabilizará
               en:

                         q_frames.qsize() = 2*tc*fps_sample

               '''

               result = processing_callback(list_clips)
               ret = result[0]
               if(not ret):
                  print('Error in processing_callback')
                  q_out.put((False, None))
                  break

               ###############################################

               q_out.put(result)


      def func_join(self, fps_sample, n_frames_proc, q_out, q_frames, q_join):

          while(True):
               ret, out = q_out.get()
               if(not ret):
                  #Nota: q_join.put((ret, flag_proc, imgs, out))
                  print('Stop in func_join') 
                  q_join.put((False, False, None, None))
                  break

               cnt = 0
               while(cnt < n_frames_proc):
                    time.sleep(1/fps_sample)
                    flag_proc, imgs = q_frames.get()
                    #Nota: en este punto ret debe ser siempre True
                    #Nota: join processing : (ret, flag_proc, imgs, out)
                    q_join.put((ret, flag_proc, imgs, out))
                    if(flag_proc):
                       cnt = cnt + 1


      def get_results(self):
          ret, flag_proc, imgs, out = self.q_join.get()
          return ret, flag_proc, imgs, out
         
      def release(self):
          self.flag_exit = True
          print('release')



if __name__ == "__main__":

   fps_sample = 25
   fps_proc = 5
   n_frames_proc = 16 #para tiempo real tiempo de computo tc debe ser tal que tc <= n_frames_proc/fps_proc
   max_tc = float(n_frames_proc)/5
   sources = 'streams.txt'
   streamProcessor = AbstractStreamProcessor(sources, fps_sample, fps_proc, n_frames_proc, do_nothing_callback_t(max_tc))
   n_streams = streamProcessor.number_streams()
   print('processing {} streams'.format(n_streams))
   streamProcessor.start()

   while(True):
       prev_time = time.time()

       ret, flag_proc, imgs, out = streamProcessor.get_results()

       if(not ret):
          break

       for i, img in enumerate(imgs):
              cv2.imshow('frame_' + str(i), img)

       if(cv2.waitKey(1) == ord('q')):
          break

       fps = int(1/(time.time() - prev_time))
       print('fps: ', fps)


   streamProcessor.release()
   cv2.destroyAllWindows()
   print('end main')

