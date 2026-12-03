/*
 * SPDX-License-Identifier: Apache-2.0
 * NCS v3.1.0 public CS Test API experiment.
 * Configuration derived from Zephyr's channel_sounding/cs_test samples.
 * Raw results are owned by this application before the callback returns.
 */
#include <zephyr/kernel.h>
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/cs.h>
#include <zephyr/console/console.h>
#include <zephyr/sys/crc.h>
#include <zephyr/sys/byteorder.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>

#define MAX_CHANNELS 35
#define MODE0_STEPS 3
#define MAX_EVENTS 8
#define RAW_CAPACITY 4096
#define PROFILE "v1-rf-switch"
#if CONFIG_BT_CTLR_SDC_CS_NUM_ANTENNAS > 1
#if defined(CONFIG_GPIO_EMUL)
#define SWITCH_BACKEND "emulated"
#else
#define SWITCH_BACKEND "external"
#endif
#else
#define SWITCH_BACKEND "none"
#endif
static uint8_t role, count = 20, prefix = 3;
static uint8_t sync_ant = CONFIG_BT_CTLR_SDC_CS_NUM_ANTENNAS;
static int offset;
static uint16_t nonce = 0x1234;
static uint8_t sync_channels[MODE0_STEPS] = {30, 31, 32};
static uint8_t channels[MAX_CHANNELS];
static unsigned int run_id;
static bool active, saved, recover;
static uint8_t saved_role, saved_count, saved_prefix;
static uint8_t saved_sync_ant;
static int saved_offset;
static uint16_t saved_nonce;
static uint8_t saved_sync_channels[MODE0_STEPS];
static uint8_t raw[RAW_CAPACITY];
static unsigned int used, events, overflow, step_index, n0, n2, empty, malformed;
static struct {
	struct bt_conn_le_cs_subevent_result result;
	unsigned int start, length;
} capture[MAX_EVENTS];
K_SEM_DEFINE(results, 0, 1);
K_SEM_DEFINE(ended, 0, 1);

static bool valid_channel(long channel)
{
	return channel >= 2 && channel <= 76 && (channel < 23 || channel > 25);
}

static bool make_channels(uint8_t r, int k, unsigned int n, unsigned int common,
			  const uint8_t sync[MODE0_STEPS])
{
	if (n < 15 || n > MAX_CHANNELS || common < MODE0_STEPS || common > n ||
	    k < -78 || k > 78 || (!r && k != 0)) {
		return false;
	}
	uint8_t candidate[MAX_CHANNELS];
	for (unsigned int j = 0; j < n; j++) {
		int base = 40 + j;
		int c = j < MODE0_STEPS ? sync[j] : base + ((r && j >= common) ? k : 0);
		if (!valid_channel(c)) {
			return false;
		}
		/* The prefix must work on both sides, including when role resets k to zero. */
		unsigned int previous_sync = j < MODE0_STEPS ? j : MODE0_STEPS;
		for (unsigned int i = 0; i < previous_sync; i++) {
			if (c == sync[i] || (j >= MODE0_STEPS && base == sync[i])) {
				return false;
			}
		}
		candidate[j] = c;
	}
	memcpy(channels, candidate, n);
	return true;
}

static void show(void)
{
	printk("CONFIG role=%u offset=%d channels=%u prefix=%u nonce=%u sync=%u,%u,%u "
	       "mode0=3 main=2 sub=255 n_ap=1 antenna=A1_B1 phy=1 "
	       "t_ip1=145 t_ip2=145 t_fcs=150 t_pm=40 t_sw=0 "
	       "subevent_us=5000 override=33 no_acl=1 profile=" PROFILE
	       " switch=" SWITCH_BACKEND " sync_ant=%u\n",
	       role, offset, count, prefix, nonce, sync_channels[0], sync_channels[1],
	       sync_channels[2], sync_ant);
	printk("CHANNELS");
	for (unsigned int j = 0; j < count; j++) {
		printk(" %u", channels[j]);
	}
	printk("\n");
}

static void result_cb(struct bt_conn_le_cs_subevent_result *r)
{
	if (!active) {
		return;
	}
	unsigned int length = r->step_data_buf ? r->step_data_buf->len : 0;
	if (events >= MAX_EVENTS || length > RAW_CAPACITY - used) {
		overflow++;
	} else {
		capture[events].result.header = r->header;
		capture[events].result.step_data_buf = NULL;
		capture[events].start = used;
		capture[events].length = length;
		if (length) {
			memcpy(raw + used, r->step_data_buf->data, length);
		}
		used += length;
		events++;
	}
	if (r->header.procedure_done_status != BT_CONN_LE_CS_PROCEDURE_INCOMPLETE) {
		k_sem_give(&results);
	}
}

static void end_cb(void)
{
	k_sem_give(&ended);
}

static const char *proc_reason(unsigned int reason)
{
	switch (reason) {
	case BT_CONN_LE_CS_PROCEDURE_NOT_ABORTED: return "NONE";
	case BT_CONN_LE_CS_PROCEDURE_ABORT_REQUESTED: return "REQUESTED";
	case BT_CONN_LE_CS_PROCEDURE_ABORT_TOO_FEW_CHANNELS: return "TOO_FEW_CHANNELS";
	case BT_CONN_LE_CS_PROCEDURE_ABORT_CHMAP_INSTANT_PASSED: return "CHMAP_INSTANT_PASSED";
	default: return "UNSPECIFIED_OR_UNKNOWN";
	}
}

static const char *sub_reason(unsigned int reason)
{
	switch (reason) {
	case BT_CONN_LE_CS_SUBEVENT_NOT_ABORTED: return "NONE";
	case BT_CONN_LE_CS_SUBEVENT_ABORT_REQUESTED: return "REQUESTED";
	case BT_CONN_LE_CS_SUBEVENT_ABORT_NO_CS_SYNC: return "NO_CS_SYNC";
	case BT_CONN_LE_CS_SUBEVENT_ABORT_SCHED_CONFLICT: return "SCHED_CONFLICT";
	default: return "UNSPECIFIED_OR_UNKNOWN";
	}
}

static void hex(const uint8_t *data, unsigned int length)
{
	for (unsigned int j = 0; j < length; j++) {
		printk("%02x", data[j]);
	}
}

static bool step_cb(struct bt_le_cs_subevent_step *s, void *unused)
{
	ARG_UNUSED(unused);
	unsigned int index = step_index++;
	printk("STEP run=%u index=%u mode=%u channel=%u nominal_mhz=%u len=%u hex=",
	       run_id, index, s->mode, s->channel, 2402U + s->channel, s->data_len);
	hex(s->data, s->data_len);
	printk("\n");
	n0 += s->mode == 0;
	n2 += s->mode == 2;
	empty += s->data_len == 0;
	if (!s->data_len) {
		return true;
	}
	if (s->mode == 0) {
		unsigned int expected = saved_role ? 3 : 5;
		if (s->data_len != expected) {
			malformed++;
			return true;
		}
		printk("MODE0 run=%u index=%u aa=%u bit_errors=%u rssi=%d antenna=%u "
		       "freq_offset_raw=%u\n", run_id, index, s->data[0] & 15,
		       s->data[0] >> 4, (int8_t)s->data[1], s->data[2],
		       saved_role ? 0xffff : sys_get_le16(s->data + 3));
	} else if (s->mode == 2) {
		if (s->data_len < 5 || (s->data_len - 1) % 4) {
			malformed++;
			return true;
		}
		for (unsigned int t = 0; t < (s->data_len - 1) / 4; t++) {
			const uint8_t *pct = s->data + 1 + t * 4;
			struct bt_le_cs_iq_sample iq = bt_le_cs_parse_pct(pct);
			unsigned int q = pct[3] & 15, ext = pct[3] >> 4;
			printk("TONE run=%u index=%u slot=%u permutation=%u pct=",
			       run_id, index, t, s->data[0]);
			hex(pct, 3);
			printk(" i=%d q=%d quality=%u extension=%u quality_ok=%u\n",
			       iq.i, iq.q, q, ext, q <= BT_HCI_LE_CS_TONE_QUALITY_MED);
		}
	}
	return true;
}

/* Check framing before calling the SDK parser, which assumes well-formed HCI data. */
static bool framing(const uint8_t *data, unsigned int length, unsigned int *steps)
{
	*steps = 0;
	while (length) {
		if (length < 3 || data[2] > length - 3) {
			return false;
		}
		unsigned int n = 3U + data[2];
		data += n;
		length -= n;
		(*steps)++;
	}
	return true;
}

static void dump(void)
{
	if (!saved) {
		printk("ERROR no_capture\n");
		return;
	}
	step_index = n0 = n2 = empty = malformed = 0;
	printk("CAPTURE run=%u role=%u offset=%d channels=%u prefix=%u nonce=%u sync=%u,%u,%u "
	       "events=%u bytes=%u overflow=%u profile=" PROFILE " switch=" SWITCH_BACKEND
	       " sync_ant=%u\n",
	       run_id, saved_role, saved_offset, saved_count, saved_prefix,
	       saved_nonce, saved_sync_channels[0], saved_sync_channels[1],
	       saved_sync_channels[2], events, used, overflow, saved_sync_ant);
	for (unsigned int e = 0; e < events; e++) {
		const struct bt_conn_le_cs_subevent_result *r = &capture[e].result;
		uint8_t *data = raw + capture[e].start;
		unsigned int length = capture[e].length, framed_steps;
		printk("RESULT run=%u event=%u steps=%u proc=%u sub=%u proc_abort=%u "
		       "sub_abort=%u abort_step=%u n_ap=%u freq_comp_raw=%u "
		       "ref_power=%d procedure_counter=%u proc_reason=%s sub_reason=%s\n",
		       run_id, e, r->header.num_steps_reported,
		       r->header.procedure_done_status, r->header.subevent_done_status,
		       r->header.procedure_abort_reason, r->header.subevent_abort_reason,
		       r->header.abort_step, r->header.num_antenna_paths,
		       r->header.frequency_compensation, r->header.reference_power_level,
		       r->header.procedure_counter, proc_reason(r->header.procedure_abort_reason),
		       sub_reason(r->header.subevent_abort_reason));
		printk("RAW run=%u event=%u bytes=%u crc32=%08x hex=", run_id, e,
		       length, crc32_ieee(data, length));
		hex(data, length);
		printk("\n");
		if (!framing(data, length, &framed_steps) ||
		    framed_steps != r->header.num_steps_reported) {
			malformed++;
			printk("ERROR raw_framing_or_step_count event=%u\n", e);
			continue;
		}
		struct net_buf_simple buf;
		net_buf_simple_init_with_data(&buf, data, length);
		while (buf.len) {
			unsigned int frame_len = 3U + buf.data[2];
			if (!buf.data[2]) {
				struct bt_le_cs_subevent_step s = {
					.mode = buf.data[0], .channel = buf.data[1],
					.data_len = 0, .data = buf.data + 3,
				};
				step_cb(&s, NULL);
			} else {
				struct net_buf_simple frame;
				net_buf_simple_init_with_data(&frame, buf.data, frame_len);
				bt_le_cs_step_data_parse(&frame, step_cb, NULL);
			}
			net_buf_simple_pull(&buf, frame_len);
		}
	}
	printk("SUMMARY run=%u steps=%u mode0=%u mode2=%u empty=%u malformed=%u "
	       "overflow=%u\n", run_id, step_index, n0, n2, empty, malformed, overflow);
}

static void run_test(unsigned int id)
{
	struct bt_le_cs_test_param p = {0};
	if (recover) {
		printk("ERROR reset_or_stop_required\n");
		return;
	}
	run_id = id;
	used = events = overflow = 0;
	saved_role = role;
	saved_sync_ant = sync_ant;
	saved_offset = offset;
	saved_count = count;
	saved_prefix = prefix;
	saved_nonce = nonce;
	memcpy(saved_sync_channels, sync_channels, sizeof(saved_sync_channels));
	saved = false;
	k_sem_reset(&results);
	k_sem_reset(&ended);
	p.main_mode = BT_CONN_LE_CS_MAIN_MODE_2;
	p.sub_mode = BT_CONN_LE_CS_SUB_MODE_UNUSED;
	p.main_mode_repetition = 0;
	p.mode_0_steps = MODE0_STEPS;
	p.role = role ? BT_CONN_LE_CS_ROLE_REFLECTOR : BT_CONN_LE_CS_ROLE_INITIATOR;
	p.rtt_type = BT_CONN_LE_CS_RTT_TYPE_AA_ONLY;
	p.cs_sync_phy = BT_CONN_LE_CS_SYNC_1M_PHY;
	p.cs_sync_antenna_selection = saved_sync_ant == 2 ?
		BT_LE_CS_TEST_CS_SYNC_ANTENNA_SELECTION_TWO :
		BT_LE_CS_TEST_CS_SYNC_ANTENNA_SELECTION_ONE;
	p.subevent_len = 5000;
	p.max_num_subevents = 1;
	p.t_ip1_time = 145;
	p.t_ip2_time = 145;
	p.t_fcs_time = 150;
	p.t_pm_time = 40;
	p.tone_antenna_config_selection = BT_LE_CS_TONE_ANTENNA_CONFIGURATION_A1_B1;
	p.transmit_power_level = BT_HCI_OP_LE_CS_TEST_MAXIMIZE_TX_POWER;
	p.initiator_snr_control = BT_LE_CS_SNR_CONTROL_NOT_USED;
	p.reflector_snr_control = BT_LE_CS_SNR_CONTROL_NOT_USED;
	p.drbg_nonce = nonce;
	p.override_config = BIT(0) | BIT(5);
	p.override_config_0.channel_map_repetition = 1;
	p.override_config_0.set.num_channels = count;
	p.override_config_0.set.channels = channels;
	p.override_config_5.cs_sync_aa_initiator = 0x4D7B8A2F;
	p.override_config_5.cs_sync_aa_reflector = 0x96F93DB1;
	active = true;
	int err = bt_le_cs_start_test(&p);
	printk("START_RETURN run=%u err=%d\n", run_id, err);
	if (err) {
		active = false;
		return;
	}
	err = k_sem_take(&results, K_SECONDS(5));
	printk("WAIT_RESULT run=%u err=%d\n", run_id, err);
	int stop_err = bt_le_cs_stop_test();
	printk("STOP_RETURN run=%u err=%d\n", run_id, stop_err);
	int end_err = stop_err ? stop_err : k_sem_take(&ended, K_SECONDS(2));
	printk("WAIT_END run=%u err=%d\n", run_id, end_err);
	active = false;
	recover = stop_err || end_err;
	/* No parsing or UART output in the result callback. */
	saved = true;
	dump();
}

static bool number(const char *text, long *value)
{
	char *end;
	errno = 0;
	*value = strtol(text, &end, 0);
	return !errno && end != text && *end == '\0';
}

static bool set_sync(const char *text)
{
	uint8_t candidate[MODE0_STEPS];
	for (unsigned int j = 0; j < MODE0_STEPS; j++) {
		char *end;
		errno = 0;
		long channel = strtol(text, &end, 10);
		char delimiter = j + 1 == MODE0_STEPS ? '\0' : ',';
		if (errno || end == text || *end != delimiter || !valid_channel(channel)) {
			return false;
		}
		candidate[j] = channel;
		text = end + 1;
	}
	if (!make_channels(role, offset, count, prefix, candidate)) {
		return false;
	}
	memcpy(sync_channels, candidate, sizeof(sync_channels));
	return true;
}

int main(void)
{
	printk("CS_MODE2_FULL profile=" PROFILE " no_acl=1\n");
	int err = bt_enable(NULL);
	if (err) {
		printk("ERROR bt_enable=%d\n", err);
		return 0;
	}
	const struct bt_le_cs_test_cb cb = {
		.le_cs_test_subevent_data_available = result_cb,
		.le_cs_test_end_complete = end_cb,
	};
	/* SDK stores a copy of the callbacks, as in the official sample. */
	err = bt_le_cs_test_cb_register(cb);
	if (err) {
		printk("ERROR callback_register=%d\n", err);
		return 0;
	}
	make_channels(role, offset, count, prefix, sync_channels);
	console_getline_init();
	show();
	while (true) {
		printk("READY role=%u\n", role);
		char *line = console_getline();
		char *arg = strchr(line, ' ');
		if (arg) {
			*arg++ = '\0';
		}
		long value = 0;
		if (!strcmp(line, "show") && !arg) {
			show();
		} else if (!strcmp(line, "dump") && !arg) {
			dump();
		} else if (!strcmp(line, "run") && (!arg || (number(arg, &value) &&
			   value >= 0 && value <= 0x7fffffff))) {
			run_test(arg ? value : run_id + 1);
		} else if (!strcmp(line, "stop") && !arg) {
			k_sem_reset(&ended);
			err = bt_le_cs_stop_test();
			int wait = err ? err : k_sem_take(&ended, K_SECONDS(2));
			recover = err || wait;
			printk("RECOVERY stop=%d end=%d\n", err, wait);
		} else if (!strcmp(line, "role") && arg &&
			   (!strcmp(arg, "initiator") || !strcmp(arg, "reflector"))) {
			role = !strcmp(arg, "reflector");
			sync_ant = role ? 1 : CONFIG_BT_CTLR_SDC_CS_NUM_ANTENNAS;
			offset = 0;
			make_channels(role, offset, count, prefix, sync_channels);
			printk("ACK role=%u offset=0\n", role);
		} else if (!strcmp(line, "sync") && arg) {
			if (set_sync(arg)) {
				printk("ACK sync=%u,%u,%u\n", sync_channels[0],
				       sync_channels[1], sync_channels[2]);
			} else {
				printk("ERROR invalid_sync\n");
			}
		} else if (!strcmp(line, "sync-ant") && arg) {
			if (number(arg, &value) && (value == 1 ||
			    (value == 2 && !role && CONFIG_BT_CTLR_SDC_CS_NUM_ANTENNAS == 2))) {
				sync_ant = value;
				printk("ACK sync_ant=%u\n", sync_ant);
			} else {
				printk("ERROR invalid_sync_ant\n");
			}
		} else if (arg && number(arg, &value) &&
			   (!strcmp(line, "offset") || !strcmp(line, "channels") ||
			    !strcmp(line, "prefix") || !strcmp(line, "nonce"))) {
			bool ok = false;
			if (!strcmp(line, "nonce")) {
				ok = value >= 0 && value <= 65535;
				if (ok) nonce = value;
			} else if (!strcmp(line, "offset")) {
				ok = value >= -78 && value <= 78 &&
				     make_channels(role, value, count, prefix, sync_channels);
				if (ok) offset = value;
			} else if (!strcmp(line, "channels")) {
				ok = value >= 15 && value <= MAX_CHANNELS &&
				     make_channels(role, offset, value, prefix, sync_channels);
				if (ok) count = value;
			} else {
				ok = value >= 3 && value <= count &&
				     make_channels(role, offset, count, value, sync_channels);
				if (ok) prefix = value;
			}
			printk("%s %s=%ld\n", ok ? "ACK" : "ERROR invalid", line, value);
		} else {
			printk("HELP role initiator|reflector; offset <MHz>; channels <15..35>; "
			       "prefix <3..channels>; sync <ch1,ch2,ch3>; sync-ant <1|2>; nonce <0..65535>; "
			       "run [id]; show; dump; stop\n");
		}
	}
	return 0;
}
