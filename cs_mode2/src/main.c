/*
 * SPDX-License-Identifier: Apache-2.0
 * Based on NCS v3.1.0 Zephyr channel_sounding/cs_test sample parameters.
 */
#include <stdio.h>
#include <string.h>
#include <zephyr/kernel.h>
#include <zephyr/console/console.h>
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/cs.h>

#define CHANNEL_COUNT 20
#define COMMON_PREFIX 3

static K_SEM_DEFINE(results, 0, 1);
static K_SEM_DEFINE(ended, 0, 1);
static uint8_t channels[CHANNEL_COUNT];
static unsigned int run_id;
static unsigned int step_index;
static unsigned int mode0_count;
static unsigned int mode2_count;
static unsigned int empty_count;

static bool step_cb(struct bt_le_cs_subevent_step *s, void *unused)
{
	ARG_UNUSED(unused);
	printk("STEP run=%u index=%u mode=%u channel=%u freq_mhz=%u len=%u\n",
	       run_id, step_index++, s->mode, s->channel, 2402U + s->channel, s->data_len);
	mode0_count += s->mode == 0;
	mode2_count += s->mode == 2;
	empty_count += s->data_len == 0;
	return true;
}

static void result_cb(struct bt_conn_le_cs_subevent_result *r)
{
	printk("RESULT run=%u steps=%u proc=%u sub=%u proc_abort=%u sub_abort=%u abort_step=%u\n",
	       run_id, r->header.num_steps_reported, r->header.procedure_done_status,
	       r->header.subevent_done_status, r->header.procedure_abort_reason,
	       r->header.subevent_abort_reason, r->header.abort_step);
	if (r->step_data_buf) {
		bt_le_cs_step_data_parse(r->step_data_buf, step_cb, NULL);
	}
	if (r->header.procedure_done_status != BT_CONN_LE_CS_PROCEDURE_INCOMPLETE) {
		k_sem_give(&results);
	}
}

static void end_cb(void)
{
	k_sem_give(&ended);
}

static void run_test(int offset)
{
	struct bt_le_cs_test_param p = {0};
	int err;

	run_id++;
	step_index = mode0_count = mode2_count = empty_count = 0;
	k_sem_reset(&results);
	k_sem_reset(&ended);
	for (unsigned int i = 0; i < CHANNEL_COUNT; i++) {
		channels[i] = 40 + i + ((CS_ROLE == 1 && i >= COMMON_PREFIX) ? offset : 0);
	}
	p.role = CS_ROLE;
	p.main_mode = BT_CONN_LE_CS_MAIN_MODE_2;
	p.sub_mode = BT_CONN_LE_CS_SUB_MODE_UNUSED;
	p.main_mode_repetition = 0;
	p.mode_0_steps = COMMON_PREFIX;
	p.rtt_type = BT_CONN_LE_CS_RTT_TYPE_AA_ONLY;
	p.cs_sync_phy = BT_CONN_LE_CS_SYNC_1M_PHY;
	p.cs_sync_antenna_selection = BT_LE_CS_TEST_CS_SYNC_ANTENNA_SELECTION_ONE;
	p.subevent_len = 5000;
	p.subevent_interval = 0;
	p.max_num_subevents = 1;
	p.transmit_power_level = BT_HCI_OP_LE_CS_TEST_MAXIMIZE_TX_POWER;
	p.t_ip1_time = 145;
	p.t_ip2_time = 145;
	p.t_fcs_time = 150;
	p.t_pm_time = 40;
	p.t_sw_time = 0;
	p.tone_antenna_config_selection = BT_LE_CS_TONE_ANTENNA_CONFIGURATION_A1_B1;
	p.initiator_snr_control = BT_LE_CS_SNR_CONTROL_NOT_USED;
	p.reflector_snr_control = BT_LE_CS_SNR_CONTROL_NOT_USED;
	p.drbg_nonce = 0x1234;
	p.override_config = BIT(0) | BIT(5);
	p.override_config_0.channel_map_repetition = 1;
	p.override_config_0.set.num_channels = CHANNEL_COUNT;
	p.override_config_0.set.channels = channels;
	p.override_config_5.cs_sync_aa_initiator = 0x4D7B8A2F;
	p.override_config_5.cs_sync_aa_reflector = 0x96F93DB1;

	printk("START run=%u role=%u offset_mhz=%d common_prefix=%u channels=%u\n",
	       run_id, CS_ROLE, offset, COMMON_PREFIX, CHANNEL_COUNT);
	err = bt_le_cs_start_test(&p);
	printk("START_RETURN run=%u err=%d\n", run_id, err);
	if (err) {
		return;
	}
	err = k_sem_take(&results, K_SECONDS(5));
	printk("WAIT_RESULT run=%u err=%d\n", run_id, err);
	err = bt_le_cs_stop_test();
	printk("STOP_RETURN run=%u err=%d\n", run_id, err);
	if (!err) {
		err = k_sem_take(&ended, K_SECONDS(2));
		printk("WAIT_END run=%u err=%d\n", run_id, err);
	}
	printk("SUMMARY run=%u mode0=%u mode2=%u empty=%u\n",
	       run_id, mode0_count, mode2_count, empty_count);
}

int main(void)
{
	printk("CS_MODE2 role=%u no_acl=1\n", CS_ROLE);
	int err = bt_enable(NULL);
	if (err) {
		printk("BT_INIT err=%d\n", err);
		return 0;
	}
	struct bt_le_cs_test_cb cb = {
		.le_cs_test_subevent_data_available = result_cb,
		.le_cs_test_end_complete = end_cb,
	};
	err = bt_le_cs_test_cb_register(cb);
	if (err) {
		printk("CB_REGISTER err=%d\n", err);
		return 0;
	}
	console_getline_init();
	printk("READY role=%u command=run_0_to_3\n", CS_ROLE);
	while (true) {
		char *line = console_getline();
		if (strncmp(line, "run ", 4) == 0 &&
		    line[4] >= '0' && line[4] <= '3' && line[5] == '\0') {
			run_test(line[4] - '0');
			printk("READY role=%u command=run_0_to_3\n", CS_ROLE);
		} else {
			printk("ERROR expected: run 0|1|2|3\n");
		}
	}
}
