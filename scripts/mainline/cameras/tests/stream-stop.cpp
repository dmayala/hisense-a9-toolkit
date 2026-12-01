// SPDX-License-Identifier: LGPL-2.1-or-later
// Real HAL lifetime/worker methods; an inert camera and blocked postprocessor.
#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <queue>
#include <set>
#include <string>
#include <thread>
#include <vector>
#include <libcamera/camera_manager.h>
#include <libcamera/internal/camera.h>
#include <libcamera/internal/pipeline_handler.h>
#include "camera_capabilities.h"
#include "camera_metadata.h"
#include "camera_request.h"
#include "camera_torch.h"
#include "post_processor.h"
#define private public
#include "camera_stream.h"
#include "camera_device.h"
#undef private
using namespace libcamera;
class FakePipe : public PipelineHandler {
public:
 using PipelineHandler::PipelineHandler;
 bool match(DeviceEnumerator *) override { return false; }
 std::unique_ptr<CameraConfiguration> generateConfiguration(Camera *,Span<const StreamRole>) override { return {}; }
 int configure(Camera *, CameraConfiguration *) override { return 0; }
 int exportFrameBuffers(Camera *,Stream *,std::vector<std::unique_ptr<FrameBuffer>> *) override { return 0; }
 int start(Camera *, const ControlList *) override { return 0; }
 int queueRequestDevice(Camera *,Request *) override { return 0; }
 void stopDevice(Camera *) override {}
};
struct SlowProcessor : PostProcessor {
 std::mutex mutex; std::condition_variable cv; bool entered=false, release=false;
 int configure(const StreamConfiguration &,const StreamConfiguration &) override { return 0; }
 void process(Camera3RequestDescriptor::StreamBuffer *buffer) override {
  std::unique_lock<std::mutex> lock(mutex); entered=true; cv.notify_all();
  cv.wait(lock,[&] { return release; }); lock.unlock();
  processComplete.emit(buffer,Status::Success);
 }
};
static std::atomic<unsigned> results{0}, errors{0};
static void result(const camera3_callback_ops_t *,const camera3_capture_result_t *r) {
 assert(r->frame_number==results.load() && r->num_output_buffers==1);
 for(unsigned i=0;i<r->num_output_buffers;i++) errors += r->output_buffers[i].status==CAMERA3_BUFFER_STATUS_ERROR;
 results++;
}
static void notify(const camera3_callback_ops_t *,const camera3_notify_msg_t *) {}
static void shutdown(bool flushing) {
 results=0;errors=0;
 CameraManager manager;
 PipelineHandlerFactory<FakePipe> factory("shutdown-test"); auto pipe=factory.create(&manager);
 auto camera=Camera::create(std::make_unique<Camera::Private>(pipe.get()),"front",{});
 auto device=CameraDevice::create(0,camera);
 camera3_callback_ops_t callbacks{}; callbacks.process_capture_result=result;callbacks.notify=notify;
 device->setCallbacks(&callbacks);
 camera3_stream_t stream{};
 device->streams_.emplace_back(device.get(),nullptr,CameraStream::Type::Internal,&stream,nullptr,0);
 auto &cs=device->streams_.back(); stream.priv=&cs;
 auto processor=std::make_unique<SlowProcessor>();auto *slow=processor.get();
 processor->processComplete.connect(&cs,[&](auto *b,auto status) {
  device->streamProcessingComplete(b,status==PostProcessor::Status::Success ? Camera3RequestDescriptor::Status::Success : Camera3RequestDescriptor::Status::Error);
 });
 cs.postProcessor_=std::move(processor);
 cs.worker_=std::make_unique<CameraStream::PostProcessorWorker>(slow); auto *worker=cs.worker_.get();worker->start();
 camera3_stream_buffer_t buffer{};buffer.stream=&stream;buffer.acquire_fence=-1;
 camera3_capture_request_t request{};request.num_output_buffers=1;request.output_buffers=&buffer;
 // Only Android post-processing remains: no sensor/request is running.
 // createRequest therefore returns null; the HAL descriptor/buffers are real.
 auto queue = [&](unsigned frame) {
  request.frame_number=frame;
  auto descriptor=std::make_unique<Camera3RequestDescriptor>(camera.get(),&request);
  auto *sb=&descriptor->buffers_[0];
  {MutexLocker lock(descriptor->streamsProcessMutex_);descriptor->pendingStreamsToProcess_.insert({&cs,sb});}
  {MutexLocker lock(device->descriptorsMutex_);device->descriptors_.push(std::move(descriptor));}
  worker->queueRequest(sb);
 };
 queue(0);
 {std::unique_lock<std::mutex> lock(slow->mutex);assert(slow->cv.wait_for(lock,std::chrono::seconds(2),[&]{return slow->entered;}));}
 queue(1); // A queued job must be returned with an error, after the active one.
 {MutexLocker lock(device->stateMutex_);device->state_=CameraDevice::State::Running;}
 std::thread stopping([&]{if(flushing) device->flush(); else device->stop();});
 bool draining=false;
 for(unsigned i=0;i<2000&&!draining;i++) {
  {MutexLocker lock(worker->mutex_);draining=worker->state_!=CameraStream::PostProcessorWorker::State::Running;}
  if(!draining)std::this_thread::sleep_for(std::chrono::milliseconds(1));
 }
 assert(draining);
 {MutexLocker lock(device->descriptorsMutex_);assert(!device->descriptors_.empty() && "stop freed a descriptor still used by post-processing");}
 {std::lock_guard<std::mutex> lock(slow->mutex);slow->release=true;slow->cv.notify_all();}
 stopping.join();
 assert(results==2 && errors==1);
 {MutexLocker lock(device->descriptorsMutex_);assert(device->descriptors_.empty());}
 if(flushing) {
  assert(device->streams_.size()==1);
  {MutexLocker lock(worker->mutex_);assert(worker->state_==CameraStream::PostProcessorWorker::State::Running);}
  queue(2); // HAL flush preserves a configured stream for the next request.
  for(unsigned i=0;i<2000&&results!=3;i++) std::this_thread::sleep_for(std::chrono::milliseconds(1));
  assert(results==3 && errors==1);
  device->stop();
 }
 assert(device->streams_.empty());
 std::puts(flushing ? "PASS production HAL flush: drain active, cancel queued, reuse stream, close" : "PASS production HAL stop: retain descriptors through worker drain; return all buffers");
}

int main() { shutdown(false); shutdown(true); }
